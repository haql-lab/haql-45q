from __future__ import annotations

import io
import os
import tempfile
import unittest
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from haql_qc import attest, bundle

from haql_45q import cli as cli_mod

SEED = b"\x5f" * 32  # fixed, deterministic test signer


def _demo_dir(tmp: Path) -> Path:
    from haql_45q.demo import write_demo

    return write_demo(tmp / "demo")


def _run(argv: list[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with mock.patch(
        "haql_45q.cli.sys.stdin", mock.Mock(isatty=lambda: False)
    ), redirect_stdout(out), redirect_stderr(err):
        code = cli_mod.main(argv)
    return code, out.getvalue(), err.getvalue()


class TestAttestationCLI(unittest.TestCase):
    def test_generate_keypair(self) -> None:
        code, text, _err = _run(["--generate-keypair"])
        self.assertEqual(code, 0)
        self.assertIn("seed (64 hex", text)

    def test_missing_sign_key_is_usage_error(self) -> None:
        saved = os.environ.pop("HAQL_ATTEST_SIGN_KEY", None)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                data_dir = _demo_dir(Path(tmp))
                code, _out, err = _run(
                    [str(data_dir), "--no-open", "--non-interactive", "--attest"]
                )
        finally:
            if saved is not None:
                os.environ["HAQL_ATTEST_SIGN_KEY"] = saved
        self.assertEqual(code, 2)
        self.assertIn("HAQL_ATTEST_SIGN_KEY", err)

    def test_in_run_attest_signs_cert_pack(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = _demo_dir(Path(tmp))
            out_dir = Path(tmp) / "out"
            seed = Path(tmp) / "seed.key"
            seed.write_text(SEED.hex(), encoding="utf-8")
            code, text, _err = _run(
                [str(data_dir), "--no-open", "-o", str(out_dir),
                 "--attest", "--sign-key", str(seed)]
            )
            self.assertEqual(code, 0, text)
            att_path = out_dir / "cert-pack.json.attest.json"
            self.assertTrue(att_path.exists())
            result = attest.verify(str(att_path))
            self.assertTrue(result.valid, result.reason)
            self.assertEqual(result.attestation["product"], "haql-45q")

    def test_tampered_cert_pack_fails_verification(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = _demo_dir(Path(tmp))
            out_dir = Path(tmp) / "out"
            seed = Path(tmp) / "seed.key"
            seed.write_text(SEED.hex(), encoding="utf-8")
            code, _text, _err = _run(
                [str(data_dir), "--no-open", "-o", str(out_dir),
                 "--attest", "--sign-key", str(seed)]
            )
            self.assertEqual(code, 0)
            pack = out_dir / "cert-pack.json"
            with pack.open("a", encoding="utf-8") as f:
                f.write(" ")
            result = attest.verify(str(out_dir / "cert-pack.json.attest.json"))
            self.assertFalse(result.valid)
            self.assertFalse(result.checks.get("file_sha256", True))

    def test_verify_clean_exits_0_tampered_exits_1(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = _demo_dir(Path(tmp))
            out_dir = Path(tmp) / "out"
            seed = Path(tmp) / "seed.key"
            seed.write_text(SEED.hex(), encoding="utf-8")
            _run([str(data_dir), "--no-open", "-o", str(out_dir),
                  "--attest", "--sign-key", str(seed)])
            att = str(out_dir / "cert-pack.json.attest.json")
            code, _o, _e = _run(["--verify", att])
            self.assertEqual(code, 0)
            (out_dir / "cert-pack.json").write_bytes(
                (out_dir / "cert-pack.json").read_bytes() + b"x"
            )
            code, _o, _e = _run(["--verify", att])
            self.assertEqual(code, 1)

    def test_standalone_attest_of_existing_pack(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = _demo_dir(Path(tmp))
            out_dir = Path(tmp) / "out"
            _run([str(data_dir), "--no-open", "-o", str(out_dir)])
            seed = Path(tmp) / "seed.key"
            seed.write_text(SEED.hex(), encoding="utf-8")
            pack = out_dir / "cert-pack.json"
            code, text, _err = _run(
                ["--attest", str(pack), "-o", str(out_dir),
                 "--sign-key", str(seed)]
            )
            self.assertEqual(code, 0, text)
            self.assertTrue((out_dir / "cert-pack.json.attest.json").exists())


class TestInspectionBundle(unittest.TestCase):
    def test_bundle_contains_pack_credits_html_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = _demo_dir(Path(tmp))
            out_dir = Path(tmp) / "out"
            seed = Path(tmp) / "seed.key"
            seed.write_text(SEED.hex(), encoding="utf-8")
            bz = Path(tmp) / "inspection.zip"
            code, text, _err = _run(
                [str(data_dir), "--no-open", "-o", str(out_dir),
                 "--attest", "--sign-key", str(seed), "--bundle", str(bz)]
            )
            self.assertEqual(code, 0, text)
            self.assertTrue(bz.exists())
            with zipfile.ZipFile(bz) as zf:
                names = set(zf.namelist())
            self.assertTrue(
                {"cert-pack.json", "cert-pack.json.attest.json",
                 "credits.csv", "cert-pack.html", "MANIFEST.json"} <= names
            )

    def test_bundle_verifies_clean(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = _demo_dir(Path(tmp))
            out_dir = Path(tmp) / "out"
            seed = Path(tmp) / "seed.key"
            seed.write_text(SEED.hex(), encoding="utf-8")
            bz = Path(tmp) / "inspection.zip"
            code, _text, _err = _run(
                [str(data_dir), "--no-open", "-o", str(out_dir),
                 "--attest", "--sign-key", str(seed), "--bundle", str(bz)]
            )
            self.assertEqual(code, 0)
            result = bundle.verify_bundle(str(bz))
            self.assertTrue(result["valid"], result)
            self.assertEqual(result["manifest"]["product"], "haql-45q")

    def test_bundle_is_deterministic_for_same_inputs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = _demo_dir(Path(tmp))
            out_dir = Path(tmp) / "out"
            seed = Path(tmp) / "seed.key"
            seed.write_text(SEED.hex(), encoding="utf-8")
            _run([str(data_dir), "--no-open", "-o", str(out_dir),
                  "--attest", "--sign-key", str(seed)])
            files = [
                out_dir / "cert-pack.json",
                out_dir / "cert-pack.json.attest.json",
                out_dir / "credits.csv",
                out_dir / "cert-pack.html",
            ]
            b1 = bundle.build_bundle(
                Path(tmp) / "a.zip", files,
                product="haql-45q", tool_version="0.1.0",
                ruleset_version="1",
            )
            b2 = bundle.build_bundle(
                Path(tmp) / "b.zip", files,
                product="haql-45q", tool_version="0.1.0",
                ruleset_version="1",
            )
            self.assertEqual(b1.read_bytes(), b2.read_bytes())

    def test_bundle_without_attestation_still_packages(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = _demo_dir(Path(tmp))
            out_dir = Path(tmp) / "out"
            bz = Path(tmp) / "plain.zip"
            code, _text, _err = _run(
                [str(data_dir), "--no-open", "-o", str(out_dir),
                 "--bundle", str(bz)]
            )
            self.assertEqual(code, 0)
            result = bundle.verify_bundle(str(bz))
            self.assertTrue(result["valid"])
            self.assertTrue(
                all("attest" not in name
                    for name in result["manifest"]["members"])
            )


if __name__ == "__main__":
    unittest.main()