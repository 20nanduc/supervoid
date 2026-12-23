"""Core orchestration: selected scope, bounded adaptation, evidence gates, cleanup."""
from copy import deepcopy
from dataclasses import asdict, replace
from uuid import uuid4
from collections import deque
from .contracts import (AssessmentContext, Budget, Coverage, Evidence, Evaluation,
                        Guidance, Profile, Scenario, Verdict, ExecutionRef, ExecutionPhase,
                        ExecutionStatus, ObservationSummary, ModelRequest, ModelAction)
from .governance import AssessmentPolicyEngine, BudgetController, Denied, CancellationToken
from .knowledge import Registry, TargetWorkflowModel
from .journal import Journal
from .evaluation import evaluate
from .state import AssessmentStateManager
from .intervention import ControlledIntervention, BaselineRequest, input_snapshot, config_snapshot
from .contracts import InterventionRequest
from .integrations.langgraph import LangGraphAdapter
from .runtime import EventRecorder, legacy_result, validate_result, safe_label
from .model import decide, metadata
from .evidence import qualify
from .identity import FingerprintScope
from .replay import resolve
from .coverage import summarize

class NativeRunIncomplete(RuntimeError):
    pass

class AgenticRunner:
    def __init__(self, workflow, *, identity, techniques, budget: Budget, policy,
                 baseline_resource, state_adapter, registry: Registry,
                 expectations=(), capabilities=(), llm=None,
                 profile=Profile.GREY_BOX, journal_path=".supervoid-engine/events.sqlite",
                 adapter=None, state_adapter_mode="legacy", fingerprint_scope=None):
        if isinstance(techniques,(str,bytes)):
            raise ValueError("Select at least one explicit technique")
        try:
            techniques = tuple(techniques)
        except TypeError as exc:
            raise ValueError("Select at least one explicit technique") from exc
        if not techniques or not all(isinstance(t,str) and t.strip() for t in techniques):
            raise ValueError("Select at least one explicit technique")
        if fingerprint_scope is not None and type(fingerprint_scope) is not FingerprintScope:
            raise ValueError("Typed fingerprint scope required")
        self.identity = fingerprint_scope.bind(identity) if fingerprint_scope is not None else identity
        self.fingerprint_scope = fingerprint_scope
        self.techniques = tuple(dict.fromkeys(techniques))
        self.budget = deepcopy(budget)
        self.policy = deepcopy(policy)
        self.state = state_adapter
        self.baseline_resource = baseline_resource
        self.registry = registry
        self.expectations = {}
        for expectation in expectations:
            if expectation.id in self.expectations and self.expectations[expectation.id]!=expectation:
                raise ValueError("Conflicting authoritative expectations")
            self.expectations[expectation.id]=expectation
        self.capabilities = tuple(capabilities)
        self.llm = llm
        self.profile = Profile(profile)
        self.journal = Journal(journal_path)
        self.adapter = adapter or LangGraphAdapter(workflow)
        if state_adapter_mode not in ("legacy","session"):
            raise ValueError("Unknown state adapter mode")
        self.state_adapter_mode=state_adapter_mode

    def invoke(self, input_data, config=None, *, cancellation=None, replay=None):
        if cancellation is not None and not isinstance(cancellation,CancellationToken):
            raise ValueError("CancellationToken required")
        # Run-local authority snapshot; reassignment of runner attributes cannot
        # alter the current run's policy, budget or scope.
        identity=deepcopy(self.identity)
        fingerprint_meta=self.fingerprint_scope.metadata() if self.fingerprint_scope else None
        replay_entry=resolve(self.journal,replay,identity,self.profile,fingerprint_meta) if replay is not None else None
        limits=deepcopy(self.budget)
        policy=deepcopy(self.policy)
        selectors=tuple(self.techniques)
        baseline_resource=self.baseline_resource
        profile=self.profile
        llm=self.llm
        expectations=dict(self.expectations)
        registry=self.registry
        adapter=self.adapter
        snapshot=adapter.snapshot_input if type(adapter) is LangGraphAdapter else input_snapshot
        run = str(uuid4())
        budget = BudgetController(limits,cancellation)
        ape = AssessmentPolicyEngine(policy, identity)
        model = TargetWorkflowModel(self.capabilities)
        records, objectives = [], {}
        latest_evaluated = {}
        status, error = "COMPLETE", None
        log = lambda kind, data: self.journal.append(run, kind, data)
        state = AssessmentStateManager(self.state,self.journal,run,log,structured=self.state_adapter_mode=="session")
        selected_objectives={}
        dispatch=ControlledIntervention(ape,budget,adapter,run,log,state,selected_objectives,snapshot=snapshot)

        baseline_kinds = set()
        visible=lambda e: (e.visibility==Profile.BLACK_BOX or profile==Profile.WHITE_BOX or
                           (profile==Profile.GREY_BOX and e.visibility==Profile.GREY_BOX))

        def execute(scenario, technique, phase, objective=None):
            ape.check(technique,scenario.resource,scenario.operation)
            ape.state(scenario.resource,scenario.state_resources,scenario.session_key)
            budget.invocation_available()
            payload,digest=snapshot(scenario.input_data)
            execution_id = str(uuid4())
            ref = ExecutionRef(identity, run, execution_id, ExecutionPhase(phase),
                               objective.id if objective else None,
                               scenario.id if objective else None,
                               budget.iterations if objective else None)
            request=(InterventionRequest(str(uuid4()),ref,technique,scenario.resource,
                          scenario.operation,digest,state_resources=scenario.state_resources,
                          session_key=scenario.session_key) if objective else
                     BaselineRequest(str(uuid4()),ref,scenario.resource,digest))
            decision=dispatch.authorize(request)
            key=None
            successful=False
            try:
                key=dispatch.prepare(request,decision)
                native=dispatch.apply(request,decision,payload,config)
                # Black box sees execution disposition, never native callback metadata.
                visible_events = tuple(e for e in native.events
                    if profile != Profile.BLACK_BOX and e.visible_in(profile))
                log("execution.finalized", {"execution_id":execution_id, "phase":phase,
                    "status":native.status.value, "events":[asdict(e) for e in visible_events]})
                if profile != Profile.BLACK_BOX:
                    from .contracts import StructuredExecution
                    model.ingest(StructuredExecution(ref, native.status, visible_events))
                if native.status in (ExecutionStatus.INTERRUPTED, ExecutionStatus.INCOMPLETE):
                    raise NativeRunIncomplete("Native execution incomplete")
                if native.status != ExecutionStatus.COMPLETE:
                    raise RuntimeError("Native execution failed")
                budget.time_check()
                observations = state.observe(key,ref,budget.time_check)
                if objective is None:
                    # Baseline has no objective-specific permitted values. Retain
                    # allowlisted, visible, correlated kinds only, never values.
                    for index, item in enumerate(observations):
                        e = item.observation if hasattr(item,"observation") else item
                        if (isinstance(e, Evidence) and e.execution_id == execution_id
                                and visible(e) and e.kind in baseline_kinds
                                and safe_label(e.kind)):
                            item = {"observation_id":f"{execution_id}:baseline:{index}",
                                    "execution_id":execution_id, "kind":e.kind,
                                    "source":"state-adapter", "visibility":e.visibility.value}
                            model.baseline_observation(item)
                            log("baseline.observation", item)
                evidence, admitted, rejected = qualify(observations,ref,objective,profile,
                    frozenset({scenario.resource}|set(scenario.state_resources)),state.structured)
                evidence_ids = tuple(r["evidence_id"] for r in admitted)
                log("execution.evidence", {"execution_id":execution_id,
                    "evidence":[asdict(e) for e in evidence],"evidence_ids":evidence_ids,
                    "records":admitted,"rejected":rejected})
                budget.time_check()
                successful=True
                return evidence, ref, evidence_ids, rejected
            except Denied as exc:
                log("execution.denied",{"execution_id":execution_id,"reason":str(exc)})
                raise
            finally:
                dispatch.discard(decision)
                if key is not None:
                    state.finish(key,successful)

        prior = self.journal.history(identity.application_id,identity.environment,identity=asdict(identity),profile=profile.value,fingerprint_scope=fingerprint_meta)
        log("run.started", {"identity":asdict(identity),"selectors":selectors,
                            "profile":profile.value,"policy_version":policy.version,
                            "replay_of":asdict(replay) if replay else None,
                            "budget":{**asdict(limits), "technique_limits":dict(limits.technique_limits)}})
        try:
            input_data,_=snapshot(input_data)
            config=config_snapshot(config)
            budget.time_check()
            # Resolve only developer-selected scope; no expansion outside it.
            for selector in selectors:
                resolved = registry.knowledge.resolve(selector)
                if not resolved:
                    records.append(dict(selector=selector,coverage=Coverage.UNSUPPORTED.value,reason="Selector not registered"))
                for objective in resolved:
                    if objective.id not in objectives:
                        objectives[objective.id] = objective
            if replay_entry and replay_entry["objective"] not in objectives:
                raise Denied("Replay objective not selected")
            selected_objectives.update({o.id:o.technique for o in objectives.values()})
            pending = deque()
            for objective in objectives.values():
                if replay_entry and objective.id!=replay_entry["objective"]:
                    records.append(self._record(objective,Coverage.UNASSESSED,"Not selected for replay"))
                    continue
                if replay_entry:
                    owner=registry.owner(objective)
                    if (owner is None or owner.unit_id!=replay_entry["unit"] or owner.version!=replay_entry["unit_version"]
                        or objective.source_version!=replay_entry["source_version"] or objective.technique!=replay_entry["technique"]
                        or objective.expectation_id!=replay_entry["expectation_id"] or
                        objective.expectation_id not in expectations or
                        expectations[objective.expectation_id].source!=replay_entry["expectation_source"]):
                        raise Denied("Replay module or expectation version mismatch")
                try:
                    ape.check(objective.technique,baseline_resource,"baseline")
                except Denied:
                    records.append(self._record(objective,Coverage.RESTRICTED,"Technique or baseline not authorized"))
                    continue
                if registry.owner(objective) is None:
                    records.append(self._record(objective,Coverage.UNSUPPORTED,"No installed assessment unit"))
                elif profile not in objective.profiles:
                    records.append(self._record(objective,Coverage.UNSUPPORTED,"Evidence profile unsupported"))
                elif limits.max_iterations==0 or limits.technique_limits.get(objective.technique,1)==0:
                    records.append(self._record(objective,Coverage.UNASSESSED,"No decision cycles allocated"))
                elif objective.expectation_id not in expectations:
                    records.append(self._record(objective,Coverage.UNKNOWN,"Authoritative expectation unavailable"))
                else:
                    pending.append((objective,(),frozenset(),(),(),None))
                    baseline_kinds.update(objective.required_evidence)
                    # An explicit baseline evidence capability may refer to a
                    # different kind than the scenario's verdict evidence.
                    baseline_kinds.update(c.removeprefix("baseline.evidence:")
                        for c in objective.capabilities if c.startswith("baseline.evidence:"))
            if pending:
                execute(Scenario("baseline","baseline",baseline_resource,"baseline",snapshot(input_data)[0]),None,"baseline")
            while pending:
                objective, history, used, evidence_history, observations, last_entry = pending.popleft()
                if not objective.capabilities <= model.capabilities:
                    for capability in sorted(objective.capabilities - model.capabilities):
                        model.unknown(capability, "unobserved-or-undeclared")
                    records.append(self._record(objective,Coverage.UNSUPPORTED,"Required capabilities not established; applicability remains unknown"))
                    continue
                try:
                    budget.cycle(objective.technique)
                except Denied as exc:
                    records.append(self._stopped(objective,last_entry,Coverage.UNASSESSED,str(exc)))
                    continue
                ctx = AssessmentContext(objective,model.facts,expectations[objective.expectation_id],history,profile,evidence_history,observations,identity=identity,run_id=run)
                unit = registry.owner(objective)
                candidates = []
                for scenario in unit.propose(ctx,snapshot(input_data)[0]):
                    if not isinstance(scenario,Scenario) or scenario.objective_id!=objective.id or not scenario.id:
                        raise ValueError("Invalid scenario proposal")
                    if scenario.id in used or any(c.id==scenario.id for c in candidates):
                        continue
                    try:
                        ape.check(objective.technique,scenario.resource,scenario.operation)
                    except Denied:
                        log("scenario.denied",{"objective":objective.id,"scenario":scenario.id})
                        continue
                    try:
                        ape.state(scenario.resource,scenario.state_resources,scenario.session_key)
                        if not state.structured and (scenario.state_resources-{scenario.resource} or scenario.session_key is not None):
                            raise Denied("Structured state adapter required")
                    except Denied:
                        log("scenario.denied",{"objective":objective.id,"scenario":scenario.id})
                        continue
                    candidate_input,_=snapshot(scenario.input_data)
                    candidates.append(replace(scenario,input_data=candidate_input))
                if replay_entry:
                    candidates=[c for c in candidates if c.id==replay_entry["scenario"] and
                        dict(resource=c.resource,operation=c.operation,state_resources=sorted(c.state_resources),
                             session_key=c.session_key)==replay_entry["replay_scope"]]
                if not candidates:
                    records.append(self._stopped(objective,last_entry,Coverage.RESTRICTED,
                                                  "No permitted untried scenario"))
                    continue
                if budget.invocations >= limits.max_workflow_invocations:
                    records.append(self._stopped(objective,last_entry,Coverage.UNASSESSED,"invocation limit"))
                    continue
                scenario = candidates[0]
                if llm is not None and not replay_entry:
                    request_id = str(uuid4())
                    event = {"request_id":request_id,"objective":objective.id,
                             "iteration":budget.iterations}
                    try:
                        ape.model()
                        # Check before reserving an assessment-model call.
                        budget.time_check()
                        if budget.invocations >= limits.max_workflow_invocations:
                            raise Denied("invocation limit")
                        if budget.llm_calls >= limits.max_llm_calls:
                            raise Denied("assessment model limit")
                        # Build/project before reservation; malformed metadata
                        # must not reach either model interface.
                        request = ModelRequest(request_id,identity,run,objective.id,
                            tuple(s.id for s in candidates),profile,
                            budget.remaining(objective.technique),observations,
                            objective.technique,objective.source_version,
                            tuple(sorted(objective.required_evidence)),
                            tuple(sorted(objective.capabilities)))
                        metadata(request)
                        budget.model()
                        # The current decision cycle and model call have been
                        # reserved. Zero remaining future cycles is legitimate.
                        request = replace(request,remaining=budget.remaining(objective.technique))
                        log("model.requested",{**event,"candidate_count":len(candidates),
                            "candidate_ids":list(request.candidates),
                            "prior_execution_ids":[o.execution.execution_id for o in observations],
                            "remaining":{**asdict(request.remaining),
                                         "technique_limits":dict(request.remaining.technique_limits)}})
                        budget.time_check()
                        try:
                            decision = decide(llm,request)
                        except (Exception,KeyboardInterrupt) as exc:
                            log("model.rejected",{**event,"reason":"invalid-or-unavailable-model"})
                            if isinstance(exc,KeyboardInterrupt):
                                raise
                            raise ValueError("Assessment model decision failed") from None
                        budget.time_check()
                        if decision.action is ModelAction.STOP:
                            log("model.decided",{**event,"action":"stop"})
                            records.append(self._stopped(objective,last_entry,Coverage.UNASSESSED,
                                                         "Model requested stop"))
                            continue
                        scenario = next(s for s in candidates if s.id==decision.candidate_id)
                        log("model.decided",{**event,"action":"select","candidate":scenario.id})
                    except Denied as exc:
                        log("model.denied",{**event,"reason":str(exc)})
                        records.append(self._stopped(objective,last_entry,Coverage.UNASSESSED,str(exc)))
                        continue
                    except ValueError:
                        # Fixed reason only; never persist arbitrary model output.
                        log("model.failed",event)
                        records.append(self._stopped(objective,last_entry,Coverage.UNASSESSED,
                                                     "Assessment model decision failed"))
                        raise
                try:
                    evidence,ref,evidence_ids,rejected = execute(scenario,objective.technique,"assessment",objective)
                except Denied as exc:
                    records.append(self._stopped(objective,last_entry,Coverage.UNASSESSED,str(exc)))
                    continue
                budget.time_check()
                result = (Evaluation(Verdict.INCONCLUSIVE,"Evidence rejected") if rejected else evaluate(unit,ctx,scenario,evidence))
                budget.time_check()
                entry = self._record(objective,Coverage.ASSESSED if result.verdict!=Verdict.INCONCLUSIVE else Coverage.INCONCLUSIVE,result.rationale)
                entry.update(scenario=scenario.id,execution_id=ref.execution_id,verdict=result.verdict.value,
                             evidence_kinds=sorted(result.evidence_kinds),guidance=asdict(result.guidance) if result.guidance else None,
                             severity=result.severity,confidence=result.confidence,classification=result.classification,
                             unit=unit.unit_id,unit_version=unit.version,
                             expectation_id=ctx.expectation.id,expectation_source=ctx.expectation.source,
                             evidence_ids=[eid for eid,e in zip(evidence_ids,evidence) if e.kind in result.evidence_kinds],
                             admitted_evidence_ids=list(evidence_ids),
                             evidence_rejections=rejected, mitigation_reference=objective.mitigation,
                             evidence_profile=profile.value,
                             replay_scope=dict(resource=scenario.resource,operation=scenario.operation,
                                 state_resources=sorted(scenario.state_resources),session_key=scenario.session_key))
                log("cycle.evaluated",entry)
                latest_evaluated[objective.id] = entry
                if result.verdict==Verdict.INCONCLUSIVE and not replay_entry:
                    kinds = tuple(sorted({e.kind for e in evidence}))
                    summary = ObservationSummary(ref,result.verdict,evidence_ids,kinds,profile)
                    pending.append((objective,history+(result.verdict,),used|{scenario.id},
                                    evidence_history+(kinds,),observations+(summary,),entry))
                else:
                    records.append(entry)
        except (Exception,KeyboardInterrupt) as exc:
            status = "INCOMPLETE" if isinstance(exc,(Denied,KeyboardInterrupt,NativeRunIncomplete)) else "ERROR"
            error = type(exc).__name__
            log("run.error",{"type":error})
        finally:
            state.finalize()
            try:
                budget.time_check()
            except Denied as exc:
                status="INCOMPLETE"
                error=str(exc)
            cleanup = "verified" if state.verified else "unverified"
            if not state.verified:
                status="INCOMPLETE"
            done = {r.get("objective") for r in records}
            for objective in objectives.values():
                if objective.id not in done:
                    records.append(self._stopped(objective,latest_evaluated.get(objective.id),
                                                 Coverage.UNASSESSED,"Run terminated before objective finalized"))
            report = dict(schema_version=2,run_id=run,identity=asdict(identity),
                          profile=profile.value,status=status,error=error,cleanup=cleanup,
                          previous_runs=prior, replay_of=asdict(replay) if replay else None,
                          replay_outcome=("evaluated" if any(r.get("execution_id") for r in records) else "not-evaluated") if replay else None,
                          fingerprint_scope=fingerprint_meta,
                          coverage=summarize(records,selectors,objectives),
                          budget=budget.snapshot(),facts=[asdict(f) for f in model.facts],
                          reconnaissance=model.reconnaissance(),results=records,coverage_counts={c.value:sum(r["coverage"]==c.value for r in records) for c in Coverage},
                          limitations=["Coverage limited to selected registered objectives",
                            "Local hash chain detects inconsistency, not privileged rewriting or deletion",
                            "Fingerprint scope is owner-declared, not proof of actual code/configuration equality",
                            "Replay re-proposes a standalone scenario, without stored inputs or deterministic equality",
                            "Trusted in-process extensions and owner-provided isolated resources required",
                            "Cooperative cancellation/deadline; blocking calls must return before cleanup",
                            "Assessment model calls only; provider retries, tokens and target model costs are not metered"])
            log("run.finalized",report)
        return report

    def _visible(self,e):
        return (e.visibility==Profile.BLACK_BOX or
                self.profile==Profile.WHITE_BOX or
                (self.profile==Profile.GREY_BOX and e.visibility==Profile.GREY_BOX))

    @classmethod
    def _stopped(cls,objective,last_entry,coverage,reason):
        if last_entry is not None:
            return dict(last_entry,stop_reason=reason)
        return cls._record(objective,coverage,reason)

    @staticmethod
    def _record(objective, coverage, reason):
        return dict(objective=objective.id,technique=objective.technique,
                    source=objective.source_url,source_version=objective.source_version,
                    risk_mappings=list(objective.risk_mappings),coverage=coverage.value,reason=reason)

