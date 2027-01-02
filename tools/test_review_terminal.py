"""Check the installed human CLI separately from the machine contract."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import patch
import json
from supervoid.review_terminal import guided_inputs, output, render_review


class Screen(StringIO):
    def isatty(self):
        return True


class DeveloperTerminal(TestCase):
    def setUp(self):
        self.args=SimpleNamespace(action="review",format="auto",token_stdin=False)
        self.refusal=dict(state="refused",stage="scope",next_action="check-portal-access-and-draft",
                          execution_authorized=False,security_verdict=None)

    def test_auto_preserves_json_on_pipe_and_for_token_input(self):
        for stream,token_stdin in [(StringIO(),False),(Screen(),True)]:
            self.args.token_stdin=token_stdin
            with redirect_stdout(stream):
                output(self.args,self.refusal)
            self.assertEqual(json.loads(stream.getvalue()),self.refusal)

    def test_errors_keep_exit_channel_and_recovery_instruction(self):
        with redirect_stdout(Screen()) as out, redirect_stderr(Screen()) as err:
            output(self.args,self.refusal,error=True)
        self.assertIn("fresh token",err.getvalue())
        self.assertEqual("",out.getvalue())
        self.args.format="json"
        with redirect_stdout(Screen()), redirect_stderr(Screen()) as err:
            output(self.args,self.refusal,error=True)
        self.assertEqual(json.loads(err.getvalue()),self.refusal)

    def test_mapping_escapes_untrusted_metadata_and_cannot_suggest_success(self):
        proposal={"connection":{"application":dict(application_id="sample",release="one",adapter_id="native"),
                                "mappings":[],"excluded_by_resource":[]},
                  "candidates":[dict(requirement="review-change",capability="a\n\033[31mFAKE\u202e",reason="structural-hint",resource_ref=None)],
                  "gaps":["different-resource"],"proposal_sha256":"f"*64,
                  "compatibility":dict(applicability="undetermined",pattern="different-resource",
                                       expectation_checked=False,next_question="Review the resource.")}
        view=render_review(dict(state="mapping",next_action="resolve-gaps",proposal=proposal))
        self.assertIn("different-resource",view)
        self.assertIn("Do not accept",view)
        for part in ("\033","\u202e","\nFAKE","--accept-proposal","--sync-report","PASS"):
            self.assertNotIn(part,view)

    def test_inconclusive_local_report_remains_unsynced(self):
        view=render_review(dict(state="local-report",next_action="review-before-sync",report_sha256="f"*64,
            summary=dict(application_control="INCONCLUSIVE",coverage="inconclusive",recovery="quarantine"),
            guidance="Inspect the independent evidence.",review_notes=["Denial conflicts with the committed change."]))
        for part in ("INCONCLUSIVE","quarantine","Sync has not been confirmed","Denial conflicts","no execution permission"):
            self.assertIn(part,view)
        self.assertNotIn("PASS",view)

    def test_guidance_uses_explicit_files_without_shell_interpolation(self):
        args=SimpleNamespace(token_stdin=False,portal_port=None,portal_cert=None,application_id=None,release=None,
             input_schema=None,python_source=None,context_file=None,configuration_file=None,share_compatibility=False)
        with patch("sys.stdin",Screen()),redirect_stdout(Screen()),patch("builtins.input",
                side_effect=["47221","folder with spaces/portal.crt","my-app","2","src/app.py","t.py","db.py","","config.json"]):
            guided_inputs(args)
        self.assertEqual(args.context_file,["t.py","db.py"])
        self.assertEqual((args.portal_port,args.python_source,args.configuration_file),(47221,"src/app.py","config.json"))
        self.assertEqual(args.portal_cert,"folder with spaces/portal.crt")

    def test_refuse_guided_automation(self):
        with patch("sys.stdin",StringIO()),redirect_stdout(Screen()),self.assertRaises(ValueError):
            guided_inputs(self.args)


if __name__=="__main__":
    main()
