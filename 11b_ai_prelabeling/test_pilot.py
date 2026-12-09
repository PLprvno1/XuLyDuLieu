import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import patch

import evaluation
import llm
import codex_pilot
from pilot import HERE, load_run, pilot_ids, predict, prompt, run_path, sources, storage
from protocol import read_object


def answer(label="Neutral"):
    return dict(predicted_sentiment=label, confidence="low", mixed_sentiment=False,
                reason="Fixture từ bộ kiểm thử.", needs_human_review=True)


def response(provider, label="Neutral"):
    text = json.dumps(answer(label))
    if provider == "gemini":
        return dict(candidates=[dict(finishReason="STOP", content={"parts": [{"text": text}]})],
                    usageMetadata=dict(promptTokenCount=100, cachedContentTokenCount=20, candidatesTokenCount=12,
                                       thoughtsTokenCount=3))
    return dict(status="completed", output=[dict(type="message", content=[dict(type="output_text", text=text)])],
                usage=dict(input_tokens=100, output_tokens=15, input_tokens_details={"cached_tokens": 20}))


class Tests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = sources(HERE.parent)

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.env = self.work / ".env"
        self.env.write_text("".join(f"{p}_API_KEY=fixture-secret\n{p}_MODEL=fixture-model\n"
                                   f"{p}_INPUT_USD_PER_MTOK=1\n{p}_CACHED_INPUT_USD_PER_MTOK=.2\n"
                                   f"{p}_OUTPUT_USD_PER_MTOK=3\n" for p in ("GEMINI", "OPENAI")), encoding="utf-8")

    def test_payload_contains_only_allowed_text_and_gold_examples(self):
        row = next(iter(self.source.rows.values())) | {"rating": "NEVER_SEND", "sentiment_weak_label": "NEVER_SEND",
                                                      "sample_group": "NEVER_SEND"}
        system, user = prompt(self.source, row)
        self.assertIn(self.source.guide.decode("utf-8-sig"), system)
        self.assertNotIn("NEVER_SEND", user)
        self.assertEqual(set(json.loads(user)["comment"]), set(storage.TEXT))
        self.assertEqual({r["sentiment"] for r in json.loads(user)["gold_examples"]}, set(storage.LABELS))
        self.assertEqual(len(pilot_ids(self.source)), 6)
        for provider in ("gemini", "openai"):
            req = llm.request(provider, "fixture-secret", "fixture-model", system, user)
            self.assertNotIn("fixture-secret", req.full_url)
            self.assertNotIn(b"fixture-secret", req.data)
            self.assertEqual(llm.prediction(provider, response(provider)), answer())
            self.assertEqual(llm.usage(provider, response(provider))["output_tokens"], 15)

    def test_schema_rejects_malformed_refusal_duplicate_and_invalid_types(self):
        for value in (answer() | {"mixed_sentiment": "false"}, answer() | {"confidence": 0.9},
                      answer() | {"reason": " "}, answer() | {"unexpected": True}):
            with self.assertRaises(ValueError):
                llm.validate(value)
        with self.assertRaises(ValueError):
            llm.strict_json('{"reason":"a","reason":"b"}')
        for provider, invalid in (("gemini", {"candidates": [{"finishReason": "MAX_TOKENS"}]}),
                                   ("openai", {"status": "completed", "output": [
                                       {"type": "message", "content": [{"type": "refusal"}]}]})):
            with self.assertRaises(ValueError):
                llm.prediction(provider, invalid)

    def test_small_run_is_bounded_persists_resumes_and_tracks_cost(self):
        for provider in ("gemini", "openai"):
            with self.subTest(provider=provider), patch.dict("os.environ", clear=True), patch.object(
                    llm, "call", return_value=(200, json.dumps(response(provider)))) as call:
                path, report = predict(self.work, self.source, provider, self.env)
                self.assertEqual(call.call_count, 6)
                self.assertEqual(report["outcome_counts"]["Neutral"], 6)
                self.assertEqual(report["flagged"], 6)
                self.assertEqual(report["known_cost_usd"], "0.000774")
                self.assertEqual(report["attempts_with_unknown_cost"], 0)
                self.assertNotIn(b"fixture-secret", (path / "manifest.json").read_bytes())
                self.assertEqual(predict(self.work, self.source, provider, self.env)[1], report)
                self.assertEqual(call.call_count, 6)
                with self.assertRaisesRegex(ValueError, "300 dự đoán"):
                    evaluation.prepare(path, self.source)

    def test_gate_and_error_resume(self):
        with patch.dict("os.environ", clear=True), patch.object(llm, "call") as call:
            with self.assertRaisesRegex(ValueError, "API_KEY"):
                predict(self.work, self.source, "gemini", self.work / "missing.env")
            with self.assertRaisesRegex(ValueError, "approve-full"):
                predict(self.work, self.source, "gemini", self.env, full=True)
            with self.assertRaisesRegex(ValueError, "pilot 6"):
                predict(self.work, self.source, "gemini", self.env, full=True, approve_full=True)
            call.assert_not_called()
            call.return_value = (429, '{"error":"fixture"}')
            with self.assertRaisesRegex(ValueError, "HTTP 429"):
                predict(self.work, self.source, "gemini", self.env)
            self.assertEqual(call.call_count, 1)
            call.return_value = (200, json.dumps(response("gemini")))
            path, report = predict(self.work, self.source, "gemini", self.env)
            self.assertEqual(report["attempted_requests"], 7)
            self.assertEqual(report["attempts_with_unknown_cost"], 1)
            self.assertEqual(load_run(path, self.source)[2][0]["raw_response"], '{"error":"fixture"}')

    def test_full_mock_then_blind_join_and_error_analysis(self):
        with patch.dict("os.environ", clear=True), patch.object(
                llm, "call", return_value=(200, json.dumps(response("openai")))) as call:
            path, _ = predict(self.work, self.source, "openai", self.env)
            _, report = predict(self.work, self.source, "openai", self.env, full=True, approve_full=True)
        self.assertEqual(call.call_count, 300)
        self.assertEqual(report["valid_predictions"], 300)
        evaluation.prepare(path, self.source)
        evaluation.prepare(path, self.source)
        pilot = evaluation.load_blind(path)
        self.assertEqual(len(pilot.rows), 75)
        self.assertTrue(all(tuple(row) == storage.BLIND and not any(row[k] for k in storage.FIELDS) for row in pilot.rows))
        _, predictions, _ = load_run(path, self.source)
        selection = evaluation.sample(self.source, predictions)
        self.assertFalse(selection.keys() & set(pilot_ids(self.source)))
        switched = {ident: answer("Positive") for ident in predictions}
        self.assertEqual({ident for ident, kind in selection.items() if kind == "random_A"},
                         {ident for ident, kind in evaluation.sample(self.source, switched).items() if kind == "random_A"})
        with self.assertRaisesRegex(ValueError, "Chưa có quyết định"):
            evaluation.analyze(path, self.source)
        store = storage.Store(path / "evaluation_human", pilot)
        store.load()
        with self.assertRaisesRegex(ValueError, "0/75"):
            evaluation.analyze(path, self.source)
        for i, ident in enumerate(store.ids):
            store.commit(ident, storage.EMPTY | dict(annotation_status="labeled", mixed_sentiment="false",
                         annotation_confidence="high", sentiment_label="Positive" if i == 0 else "Neutral"))
        result = read_object((evaluation.analyze(path, self.source) / "analysis.json").read_bytes())
        self.assertEqual(result["subsets"]["all_75"]["agreement_count"], 74)
        self.assertEqual(result["subsets"]["random_A"]["n"], 30)
        self.assertEqual(result["subsets"]["priority_20"]["n"], 20)
        self.assertEqual(result["error_patterns"], [dict(human="Positive", ai="Neutral", n=1)])
        store.results.write_bytes(store.results.read_bytes() + b"\r\n")
        with self.assertRaisesRegex(ValueError, "SHA256"):
            evaluation.analyze(path, self.source)

    def test_codex_native_pilot_is_distinct_and_cannot_publish_evaluation_yet(self):
        path = run_path(HERE, codex_pilot.RUN_ID)
        manifest, predictions, attempts = load_run(path, self.source)
        self.assertEqual(manifest["provider"], "codex_direct")
        self.assertEqual(manifest["prediction_origin"], "native_codex_inference")
        self.assertEqual(manifest["api_calls"], 0)
        self.assertEqual(len(predictions), 6)
        self.assertTrue(all(row["response_origin"] == "native_codex" and row["usage"] is None
                            and row["external_api_call"] is False for row in attempts))
        self.assertTrue(all(len(row["raw_comment"]) > 0 for row in self.source.rows.values()))
        with self.assertRaisesRegex(ValueError, "300 dự đoán"):
            evaluation.prepare(path, self.source)
        self.assertFalse((path / "evaluation_packet").exists())


if __name__ == "__main__":
    main()
