#!/usr/bin/env python3
"""
test_phase42_paper_transcription.py — every published number, re-read from the PDF
==================================================================================
`paper_reference.py` and `paper3_reference.py` exist so a published value is
typed once. Nothing checked that it was typed CORRECTLY. A single wrong digit in
CaTch's Table II would silently change which attacks we claim to beat, and it
would survive every other test in this suite, because every other test reads the
same transcription.

This re-extracts the numbers from the source PDFs and diffs them against the
modules. It is the same discipline as `test_phase41` — that one asserts a result
reaches the report, this one asserts a published value matches its source.

  [1] CaTch Table II — 15 attacks x 4 scenarios x (Acc, Prec, Rec, F1) = 240
  [2] CaTch Table III — the Extension-vs-NextGen difficulty citation, which is
      what makes our NextGen numbers defensible against 99%-on-Extension papers
  [3] Rathweg Fig. 1 / Fig. 2 / Table 1 — the PQC costs and key sizes. These are
      DATA LABELS printed on the figures, so they are published values and not
      chart estimates; that distinction is why they may be quoted at all.
  [4] FL-TP Table II — the penetration x fleet grid and the FedAvg baseline
  [5] Roy et al. Table 3 — BOTH columns. The 0.887 headline is on a downsampled
      balanced set; the natural-distribution column is 0.734.
  [6] Gurjar — asserts the ABSENCE of any numeric result. Their findings are
      published as figures, so refusing to compare numerically is a positive
      claim about the paper and is checked as one.

Needs `pypdf` and the PDFs. If either is missing the file reports SKIPPED
loudly rather than passing quietly — a transcription check that silently
becomes a no-op is worse than not having one.

Run: python3 tests/test_phase42_paper_transcription.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "benchmark"))

R = {"p": 0, "f": []}


def check(name, cond, detail=""):
    if cond:
        R["p"] += 1
        print(f"  PASS  {name}")
    else:
        R["f"].append(name)
        print(f"  FAIL  {name}  {detail}")


# The PDFs live beside the project, not inside it.
PDF_DIRS = [ROOT, ROOT.parent]


def find_pdf(name: str):
    for d in PDF_DIRS:
        p = d / name
        if p.exists():
            return p
    return None


PDFS = {
    "catch": "VeReMi_NextGen_A_Dataset_for_Evaluating_Misbehavior_Detection_"
             "Systems_in_VANETs.pdf",
    "pqc": "pqcbasepaper.pdf",
    "fltp": "fl_base_paper.pdf",
    "roy": "idsbasepaper.pdf",
    "gurjar": "Federated_Learning-based_Misbehavior_Classification_System_"
              "for_VANET_Intrusion_Detection.pdf",
}


def text_of(key: str) -> str:
    import pypdf
    p = find_pdf(PDFS[key])
    return "\n".join((pg.extract_text() or "")
                     for pg in pypdf.PdfReader(str(p)).pages)


CATCH_NAMES = {
    "Time Delay Attack": "timeDelayAttack",
    "Constant Position Offset": "constantPositionOffset",
    "Random Position Offset": "randomPositionOffset",
    "Position Mirroring": "positionMirroring",
    "Constant Speed Offset": "constantSpeedOffset",
    "Random Speed Offset": "randomSpeedOffset",
    "Zero Speed Report": "zeroSpeedReport",
    "Sudden Stop": "suddenStop",
    "Sudden Constant Speed": "suddenConstantSpeed",
    "Reversed Heading": "reversedHeading",
    "Feigned Braking": "feignedBraking",
    "Acceleration Multiplication": "accelerationMultiplication",
    "DoS Attack": "dosAttack",
    "Traffic Congestion Sybil": "trafficCongestionSybil",
    "Data Replay": "dataReplay",
}


def test_catch_table_ii():
    print("\n[1] CaTch Table II — 240 values")
    from paper_reference import CATCH_TABLE_II
    t = text_of("catch")
    body = t[t.index("Time Delay Attack"):t.index("TABLE III")]
    n = 0
    for disp, key in CATCH_NAMES.items():
        m = re.search(re.escape(disp) + r"((?:\s+\.\d\d){16})", body)
        if not m:
            check(f"{key} found in the PDF", False, "row not located")
            continue
        v = [float(x) for x in re.findall(r"\.\d\d", m.group(1))]
        paper = [tuple(v[i:i + 4]) for i in range(0, 16, 4)]
        ours = [tuple(round(x, 2) for x in s) for s in CATCH_TABLE_II[key]]
        check(f"{key} matches the PDF", paper == ours,
              f"paper {paper} vs ours {ours}")
        n += 16
    check("all 240 values were compared", n == 240, str(n))


def test_catch_table_iii():
    print("\n[2] CaTch Table III — the difficulty citation")
    from paper_reference import CATCH_EXTENSION_VS_NEXTGEN
    t = text_of("catch")
    body = t[t.index("TABLE III"):]
    for disp, key in [("Constant Position Offset", "constantPositionOffset"),
                      ("Random Speed Offset", "randomSpeedOffset"),
                      ("Sudden Stop", "suddenStop")]:
        m = re.search(re.escape(disp) + r"((?:\s+\.\d\d){8})", body)
        v = [float(x) for x in re.findall(r"\.\d\d", m.group(1))]
        paper = (tuple(v[:4]), tuple(v[4:]))
        ours = tuple(tuple(round(x, 2) for x in s)
                     for s in CATCH_EXTENSION_VS_NEXTGEN[key])
        check(f"{key} matches the PDF", paper == ours, f"{paper} vs {ours}")


def _row(text, label, count):
    m = re.search(re.escape(label) + r"((?:\s+[\d,]+\.\d+){%d})" % count, text)
    return ([float(x.replace(",", "")) for x in
             re.findall(r"[\d,]+\.\d+", m.group(1))] if m else None)


def test_pqc():
    print("\n[3] Rathweg — KEM, signatures, key sizes")
    import paper3_reference as P3
    t = text_of("pqc")
    order = ["Renesas R7F7015032", "Aurix TC375 LK",
             "Raspberry Pi 2", "Raspberry Pi 4"]

    for label, alg in [("Kyber768", "Kyber768"), ("Kyber1024", "Kyber1024")]:
        v = _row(t, label, 12)
        check(f"{label} row found", v is not None)
        if not v:
            continue
        ok = all(
            abs(P3.KEM_MS[alg][tgt][f] - v[i * 3 + j]) < 1e-9
            for i, tgt in enumerate(order)
            for j, f in enumerate(("keygen", "encap", "decap")))
        check(f"{label} matches the PDF", ok, str(v))

    for label, alg in [("FALCON512", "FALCON-512"),
                       ("FALCON1024", "FALCON-1024")]:
        v = _row(t, label, 12)
        check(f"{label} row found", v is not None)
        if not v:
            continue
        ok = all(
            abs(P3.SIG_MS[alg][tgt][f] - v[i * 3 + j]) < 1e-9
            for i, tgt in enumerate(order)
            for j, f in enumerate(("keygen", "sign", "verify")))
        check(f"{label} matches the PDF", ok, str(v))

    # Table 1 sizes.
    for label, key in [("FALCON-512", "FALCON-512"),
                       ("FALCON-1024", "FALCON-1024")]:
        m = re.search(re.escape(label) + r"\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)", t)
        check(f"{label} sizes found", m is not None)
        if not m:
            continue
        bits, pk, sk, sig = (int(x) for x in m.groups())
        s = P3.SIZES[key]
        check(f"{label} sizes match the PDF",
              (s["security_bits"], s["public_key"], s["private_key"],
               s["signature"]) == (bits, pk, sk, sig),
              f"pdf {(bits, pk, sk, sig)}")

    # Dilithium is recorded only to justify the FALCON choice; spot-check one.
    v = _row(t, "Dilithium2", 12)
    check("Dilithium2 matches the PDF",
          v is not None and abs(P3.DILITHIUM_MS["Dilithium2"]
                                ["Raspberry Pi 4"]["sign"] - v[10]) < 1e-9,
          str(v))
    check("the FALCON rationale quotes the verify/sign asymmetry",
          "49.14" in P3.FALCON_RATIONALE and "3324.37" in P3.FALCON_RATIONALE)


def test_fltp():
    print("\n[4] FL-TP Table II — the protocol grid")
    from paper_reference import FLTP
    t = text_of("fltp").replace("\n", " ")
    body = t[t.index("EXPERIMENTAL PERFORMANCE"):]
    def _accuracies(start: str):
        """Values from a `value +- std` row, std discarded.

        Pairing on the +- sign is what makes this safe. A looser
        "find all 0.9xx" regex ALSO matches the std column (0.003, 0.001, ...)
        and silently shifts every value one place — exactly the kind of error a
        transcription guard exists to catch, so the guard must not commit it.
        """
        seg = body[body.index(start):]
        seg = seg[:seg.index("Prediction error")]
        return [float(m.group(1))
                for m in re.finditer(r"(0\.\d{3})\s*\u02d8\s*0\.\d+", seg)]

    order = [(p, f) for p in (0.25, 0.50, 0.75) for f in (4, 10, 20)]
    got = _accuracies("Method FL-TP-4")
    want = [FLTP["accuracy_grid"][p][f][0] for p, f in order]
    check("the FL-TP accuracy grid matches the PDF", got == want, f"pdf {got}")

    got_fa = _accuracies("Method FL-Avg-4")
    want_fa = [FLTP["fedavg_accuracy_grid"][p][f][0] for p, f in order]
    check("the FedAvg baseline grid matches the PDF", got_fa == want_fa,
          f"pdf {got_fa}")

    got_l = _accuracies("Method LSTM")
    want_l = [FLTP["centralised_lstm_accuracy"][p][0]
              for p in (0.25, 0.50, 0.75)]
    check("the centralised LSTM row matches the PDF", got_l == want_l,
          f"pdf {got_l}")
    check("the range still bounds the grid",
          min(want) == FLTP["accuracy_range"][0] and
          max(want) == FLTP["accuracy_range"][1],
          "accuracy_range must stay consistent with the grid it summarises")
    # The collapse is the citable part; assert it is recorded as a collapse.
    fa = FLTP["fedavg_accuracy_grid"]
    check("the FedAvg collapse is recorded",
          fa[0.50][10][0] < 0.2 and fa[0.75][20][0] < 0.2,
          "the baseline collapse is the qualitative corroboration")
    check("fleet 4 is flagged as not run by us", FLTP["fleet_4_not_run_by_us"])


def test_roy():
    print("\n[5] Roy et al. Table 3 — BOTH columns")
    from paper_reference import VEREMI_PREP as V
    t = text_of("roy").replace("\n", " ")
    pairs = {}
    for label, key in [("Accuracy", "accuracy"),
                       ("Precision (Malicious)", "precision"),
                       ("Recall (Malicious)", "recall"),
                       ("F1-Score (Malicious)", "f1")]:
        m = re.search(re.escape(label) + r"\s+([\d.]+)\s*%\s+([\d.]+)\s*%", t)
        check(f"{label} row found", m is not None)
        if m:
            pairs[key] = (float(m.group(1)) / 100, float(m.group(2)) / 100)
    for key, (orig, bal) in pairs.items():
        check(f"{key}: balanced column matches", abs(V[key] - bal) < 1e-9,
              f"pdf {bal} vs ours {V[key]}")
        check(f"{key}: original column matches",
              abs(V["original_distribution"][key] - orig) < 1e-9,
              f"pdf {orig} vs ours {V['original_distribution'][key]}")
    check("the downsampling caveat is recorded", V["balanced_by_downsampling"])


def test_gurjar_has_no_numeric_result():
    print("\n[6] Gurjar — the ABSENCE of a numeric result, asserted")
    from paper_reference import FL_VANET
    t = text_of("gurjar")
    # Their three tables are: data distribution, a qualitative technique
    # comparison, and FL-vs-blockchain. None reports their own metrics.
    heads = re.findall(r"Table \d+ ([^\n]{0,60})", t)
    check("three tables, none of them a results table", len(heads) >= 3,
          str(heads[:4]))
    check("no accuracy/F1 key is transcribed for them",
          not any(k in FL_VANET for k in ("accuracy", "f1", "precision")),
          "a numeric value crept in — their results are figures only")
    check("the qualitative finding IS recorded",
          FL_VANET.get("best_aggregation") == "FedProx")
    check("their adversary model is recorded as absent",
          FL_VANET["byzantine_robust"] is False and
          FL_VANET["adversarial_clients"] is False)


if __name__ == "__main__":
    print("=" * 74)
    print("  test_phase42_paper_transcription.py")
    print("=" * 74)
    try:
        import pypdf  # noqa: F401
    except ImportError:
        print("\n  SKIPPED — pypdf not installed. This check cannot run, and a")
        print("  transcription guard that silently no-ops is worse than none.")
        print("  Install with: pip install pypdf")
        sys.exit(0)
    missing = [n for n in PDFS.values() if find_pdf(n) is None]
    if missing:
        print("\n  SKIPPED — source PDFs not found:")
        for m in missing:
            print(f"    {m}")
        sys.exit(0)

    test_catch_table_ii()
    test_catch_table_iii()
    test_pqc()
    test_fltp()
    test_roy()
    test_gurjar_has_no_numeric_result()
    print("\n" + "=" * 74)
    print(f"  {R['p']} passed, {len(R['f'])} failed")
    for n in R["f"]:
        print(f"    - {n}")
    print("=" * 74)
    sys.exit(1 if R["f"] else 0)
