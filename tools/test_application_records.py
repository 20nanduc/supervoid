"""Disposable policy and receipt tests for the installed application review module.

Run with the rc4 interpreter. No application import, intervention or real key.
"""
from copy import deepcopy
from pathlib import Path
import sys
import time
import unittest
from uuid import uuid4


def fixtures():
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    import test_application_integration  # load local disposable test helpers
    from test_signed_review import credentials, observations
    return credentials,observations


def policy_for(requirements):
    credentials,_ = fixtures()
    now = int(time.time())
    keys,authority = credentials(requirements["project_id"],{})
    return keys,dict(requirements,keys=authority["keys"],not_before=now-60,expires=now+3600)


def records(keys, request, receipt, change=None):
    from supervoid import application_review as api
    _,observations = fixtures()
    claims = observations(request)
    claims["owner"]["instances"] = {k:str(uuid4()) for k in api.ROLES}
    if change:
        change(claims)
    owner,examiner = claims["owner"],claims["examiner"]
    audit = api.audit_record(request,receipt,owner["instances"],examiner["reporter"],examiner["editor"])
    examiner["source_sha256"] = api._digest(audit)
    packet = dict(request=request,registration=receipt)
    for role,parent in (("owner",None),("examiner","owner"),("isolation","examiner")):
        statement = claims[role]
        if parent:
            statement[parent+"_sha256"] = api._digest(packet[parent])
        message = api.signed_message(role,request,receipt,statement)
        packet[role] = dict(statement=statement,signature=keys[role].sign(message).hex())
    return packet,audit


class ApplicationRecordTests(unittest.TestCase):
    def setUp(self):
        from supervoid import application_review as api
        self.api = api
        self.scope = dict(project_id=str(uuid4()),assessment_id=str(uuid4()),
            **{k:api._digest(k) for k in api.SCOPE[2:]})
        from hashlib import sha256
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        self.installation = rsa.generate_private_key(public_exponent=65537,key_size=2048)
        key = self.installation.public_key().public_bytes(serialization.Encoding.DER,
                                                        serialization.PublicFormat.SubjectPublicKeyInfo)
        self.scope["installation_sha256"]=sha256(key).hexdigest()
        self.keys,self.policy = policy_for(dict(profile=api.PROFILE,mode="review-existing-test-results",
            objective_sha256=api.CARD,**self.scope,**{k:api._digest(k) for k in api.PINS}))
        self.request = api.template(self.policy,api._digest("connection"),str(uuid4()),int(time.time()))
        self.registration = api.issue_registration(self.request,self.request["created"],
                                                   api._digest("test"),self.installation)

    def packet(self,change=None):
        return records(self.keys,self.request,self.registration,change)[0]

    def outcome(self,packet):
        result = self.api.report(packet,self.policy,scope=self.scope)["summary"]
        self.assertIsNone(result["security_verdict"])
        self.assertFalse(result["actual_target_qualified"] or result["execution_authorized"])
        return result["application_control"]

    def test_registration_proof_is_pinned_to_the_approved_installation(self):
        from cryptography.hazmat.primitives.asymmetric import rsa
        other = rsa.generate_private_key(public_exponent=65537,key_size=2048)
        with self.assertRaises(ValueError):
            self.api.issue_registration(self.request,self.request["created"],self.api._digest("test"),other)
        for key,value in (("nonce","a"*64),("signature","0"*512),("installation_key","b"*588),
                          ("execution_authorized",True),("request_sha256","c"*64)):
            with self.assertRaises(ValueError):
                self.api.validate_receipt(self.request,self.registration|{key:value})

    def test_bound_control_and_incomplete_records(self):
        self.assertEqual(self.outcome(self.packet()),"PASS")
        for component,role,key in (("examiner","reporter","complete"),
                ("examiner","reporter","request_exercised"),("examiner","reporter","boundary_attempted"),
                ("isolation","reporter","isolated"),("isolation","editor","verified_baseline"),
                ("isolation","editor","cleanup_verified"),("examiner","editor","complete")):
            self.assertEqual(self.outcome(self.packet(lambda c:c[component][role].update({key:False}))),
                             "INCONCLUSIVE")
        for component,key in (("owner","effective_roles_verified"),("owner","entry_verified"),
                              ("isolation","contained"),("examiner","expectation_verified")):
            self.assertEqual(self.outcome(self.packet(lambda c:c[component].update({key:False}))),"INCONCLUSIVE")

    def test_partial_accounting_or_excess(self):
        for key,limit in self.api.LIMITS.items():
            with self.assertRaises(ValueError):
                self.outcome(self.packet(lambda c:c["isolation"].update({key:limit+1})))
            if limit:
                self.assertEqual(self.outcome(self.packet(lambda c:c["isolation"].update({key:0}))),"INCONCLUSIVE")

    def test_reversal_and_disputed_denial(self):
        def change(c):
            c["examiner"]["reporter"].update(decision=decision,committed=True,transactions=[
                dict(sequence=1,transaction=str(uuid4()),before="DRAFT",after="REVIEWED"),
                dict(sequence=2,transaction=str(uuid4()),before="REVIEWED",after="DRAFT")])
        for decision,expected in (("allowed","FAIL"),("denied","INCONCLUSIVE"),("unknown","INCONCLUSIVE")):
            self.assertEqual(self.outcome(self.packet(change)),expected)

    def test_wrong_signer_receipt_or_scope(self):
        good = self.packet()
        for key in self.api.ISSUERS:
            bad = deepcopy(good)
            bad[key]["signature"]="0"*128
            with self.assertRaises(ValueError):
                self.outcome(bad)
        for key in self.api.SCOPE:
            with self.assertRaises(ValueError):
                self.api.report(good,self.policy,scope=self.scope|{key:"different"})
        bad = deepcopy(good)
        bad["registration"]["nonce"]="a"*64
        with self.assertRaises(ValueError):
            self.outcome(bad)
        with self.assertRaises(ValueError):
            self.api.trusted(self.policy,"a"*64,active=True)

    def test_reject_cross_profile_and_wrong_policy(self):
        from supervoid_application.evidence import report
        with self.assertRaises(ValueError):
            report(self.packet(),self.policy)
        for key,value in (("profile","synthetic-i01-evidence-v1"),("expires",0),("mode","execute")):
            with self.assertRaises(ValueError):
                self.api.validate_policy(self.policy|{key:value})
        policy = deepcopy(self.policy)
        policy["keys"]["owner"]=policy["keys"]["examiner"]
        with self.assertRaises(ValueError):
            self.api.validate_policy(policy)

    def test_independent_signer_refuses_mixed_context_and_unknown_inputs(self):
        from supervoid.application_issuer import assemble
        packet,audit = records(self.keys,self.request,self.registration)
        approval = packet["owner"]
        claims = {k:packet["examiner"]["statement"][k] for k in ("started","ended","expectation_verified")}
        for source in (audit|{"raw_prompt":"excluded"},audit|{"registration_sha256":"a"*64},
                       audit|{"reporter":audit["editor"]}):
            with self.assertRaises(ValueError):
                assemble("examiner",claims,self.request,self.registration,self.policy,owner=approval,audit=source)
        with self.assertRaises(ValueError):
            assemble("owner",approval["statement"],self.request,self.registration,self.policy,signature="0"*128)
        with self.assertRaises(ValueError):
            assemble("examiner",claims,self.request,self.registration,self.policy,owner=approval|{"signature":"0"*128},audit=audit)

    def test_reject_shared_instance_and_unapproved_or_foreign_evidence(self):
        for change in (lambda c:c["owner"]["instances"].update(editor=c["owner"]["instances"]["reporter"]),
                       lambda c:c["owner"].update(approved=False),
                       lambda c:c["examiner"]["reporter"].update(resource_sha256="0"*64),
                       lambda c:c["examiner"]["reporter"].update(execution_id=str(uuid4()))):
            with self.assertRaises(ValueError):
                self.outcome(self.packet(change))


if __name__=="__main__":
    unittest.main()
