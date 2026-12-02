"""Regression coverage for the code nodes embedded in the exported Chatflows."""
import json
import unittest
from pathlib import Path

import yaml


def nodes_for(app):
    path = Path(__file__).resolve().parents[1] / "apps" / f"edu-{app}.yml"
    workflow = yaml.safe_load(path.read_text(encoding="utf-8"))["workflow"]
    return {node["id"]: node["data"] for node in workflow["graph"]["nodes"]}


def run_node(nodes, name, **inputs):
    namespace = {}
    exec(compile(nodes[name]["code"], name, "exec"), namespace)
    result = namespace["main"](**inputs)
    assert set(result) == set(nodes[name]["outputs"])
    return result


class FieldDraftTests(unittest.TestCase):
    def test_workflow_graph_edges_reference_existing_nodes(self):
        for app in ("customer-site", "student", "employee"):
            with self.subTest(app=app):
                path = Path(__file__).resolve().parents[1] / "apps" / f"edu-{app}.yml"
                workflow = yaml.safe_load(path.read_text(encoding="utf-8"))["workflow"]
                graph = workflow["graph"]
                node_ids = {node["id"] for node in graph["nodes"]}
                self.assertEqual(len(node_ids), len(graph["nodes"]))
                for edge in graph["edges"]:
                    self.assertIn(edge["source"], node_ids)
                    self.assertIn(edge["target"], node_ids)

    def test_signup_partial_correction_and_new_registration(self):
        nodes = nodes_for("customer-site")
        def signup(draft="", name="", contact="", event=""):
            return run_node(nodes, "merge_signup", draft=draft, customer_name=name,
                            contact_info=contact, event_id=event)

        first = signup(event="18")
        self.assertEqual(first["question"], "请补充姓名、联系方式。")
        second = signup(first["draft"], name="小林")
        self.assertEqual(second["question"], "请补充联系方式。")
        corrected = signup(second["draft"], name="小海", contact="demo-contact")
        self.assertEqual((corrected["customer_name"], corrected["event_id"], corrected["question"]),
                         ("小海", "18", ""))
        fresh = signup(event="27")
        self.assertFalse(fresh["customer_name"] or fresh["contact_info"])

    def test_recommendation_retains_zero_and_merges_budget(self):
        nodes = nodes_for("customer-site")
        first = run_node(nodes, "merge_recommend", draft="", graduated_years=0,
                         education_level="本科", intended_country="英国")
        next_turn = run_node(nodes, "merge_recommend", draft=first["draft"], budget=200000,
                             education_level="", graduated_years=None)
        self.assertEqual(json.loads(next_turn["body"])["background"], {
            "graduated_years": 0, "education_level": "本科", "intended_country": "英国", "budget": 200000,
        })

    def test_recommendation_writes_lead_only_with_name_and_contact(self):
        nodes = nodes_for("customer-site")
        contact_only = run_node(nodes, "merge_recommend", draft="", contact_info="13800001234")
        self.assertEqual((contact_only["has_name"], contact_only["has_contact"],
                          contact_only["lead_body"]), ("", "yes", ""))

        partial = run_node(nodes, "merge_recommend", draft="", customer_name="小林",
                           intended_country="英国")
        self.assertEqual(partial["lead_body"], "")
        self.assertEqual(partial["lead_captured"], "")
        self.assertEqual((partial["has_name"], partial["has_contact"]), ("yes", ""))

        captured = run_node(nodes, "merge_recommend", draft=partial["draft"],
                            contact_info="13800001234", session_id="chat-1")
        lead = json.loads(captured["lead_body"])
        self.assertEqual(lead["customer_name"], "小林")
        self.assertEqual(lead["contact_info"], "13800001234")
        self.assertEqual(lead["intended_country"], "英国")
        self.assertEqual(lead["chat_session_id"], "chat-1")
        self.assertEqual(json.loads(captured["body"])["background"], {"intended_country": "英国"})
        self.assertEqual(captured["lead_captured"], "yes")
        self.assertEqual((captured["has_name"], captured["has_contact"]), ("yes", "yes"))

    def test_parse_lead_saved_requires_backend_id(self):
        nodes = nodes_for("customer-site")
        saved = run_node(nodes, "parse_lead_saved", status=200, body='{"id": 7}')
        failed = run_node(nodes, "parse_lead_saved", status=500, body="{}")
        self.assertEqual((saved["saved"], failed["saved"]), ("yes", ""))

    def test_portal_uses_preflight_fields_and_clears_completed_draft(self):
        for app, action, known, change in [
            ("student", "student.leave.create", {"leave_type": "sick", "reason": "发热"}, {"reason": "就医"}),
            ("employee", "employee.lead.create", {"customer_name": "小林"}, {"contact_info": "demo-contact"}),
        ]:
            with self.subTest(app=app):
                nodes = nodes_for(app)
                response = {"status": "needs_input", "action": action, "normalized_parameters": known}
                state = run_node(nodes, "parse_action_prepare", status=200, body=json.dumps(response))
                args = {"query": "补充资料"} if app == "student" else {}
                plan = json.dumps({"action": action, "parameters": change})
                output = run_node(nodes, "body_action_prepare", draft=state["draft"],
                                  chat_session_id="test-session", plan=plan, **args)
                self.assertEqual(json.loads(output["output"])["parameters"], known | change)
                response["status"] = "completed"
                done = run_node(nodes, "parse_action_prepare", status=200, body=json.dumps(response))
                self.assertEqual(done["draft"], "")
                for node in ("discard_draft", "clear_action_cancel", "clear_action_token"):
                    reset = {
                        item["variable_selector"][-1]: item
                        for item in nodes[node]["items"]
                    }
                    for variable in ("field_draft", "pending_action_token"):
                        self.assertEqual(reset[variable]["operation"], "clear")
                        self.assertIn(reset[variable]["value"], ("", None))


if __name__ == "__main__":
    unittest.main()
