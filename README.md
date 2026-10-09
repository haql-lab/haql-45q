# haql-45q

A 45Q carbon-sequestration MRV packager: mass balance, Subpart RR readiness and
credit computation from capture, injection, monitoring and lab exports. Offline,
deterministic, findings traceable to the row.

```
haql-45q demo                # writes a synthetic facility into demo_45q/
haql-45q demo_45q            # accountant mode: default file names in a dir
haql-45q -i dir --no-open    # engineer mode: explicit flags, no prompts
```

Four CSV inputs plus a facility JSON, all under one directory:

| file            | role                                                        |
|-----------------|-------------------------------------------------------------|
| `capture.csv`   | monthly CO2 captured (mt) per facility                      |
| `injection.csv` | monthly CO2 injected (mt), formation, depth per well        |
| `monitoring.csv`| quarterly Subpart RR monitoring coverage, leak events, mt   |
| `lab.csv`       | quarterly lab analyses (purity %)                           |
| `config.json`   | facility identity, reporting year, formation, construction  |

Outputs:

| file             | role                                   |
|------------------|----------------------------------------|
| `cert-pack.json` | machine-checkable certification pack   |
| `cert-pack.html` | self-contained offline client page     |
| `credits.csv`    | annual 45Q credit schedule             |

## Purpose

The 45Q credit turns monitored CO2 into a number. haql-45q keeps the monitored
number and the statutory number from drifting apart: same issues feed the JSON,
the HTML client page, and the credit schedule.

* mass balance: `captured − injected − emissions ≈ 0` per year
* storage: formation consistency, leak-event detection, emission tolerance
* compliance: Subpart RR quarterly coverage, MVA plan, reporting deadline
* credits: 12-year window, post-IRA ($85/$60/$180) vs inflation-adjusted
  pre-IRA rates, Form-8933-ready schedule

Credit rates are statutory values from §45Q as amended by the Inflation
Reduction Act (2022); inflation-adjusted pre-IRA values are the IRS-published
annual figures and are re-reviewed each IRS publication. Nothing here is tax
advice.

## Exit codes

`0` ok · `1` findings at/above `--fail-on` · `2` usage · `3` license required
and not satisfied.

## Attestation & inspection bundle

The certification pack is a claim, so it should be signable. haql-45q signs
`cert-pack.json` the same way the other haql tools do (Ed25519, file-hash +
findings-root, key from `--sign-key` or the `HAQL_QC_SIGN_KEY` env var) and can
package everything into a deterministic inspection bundle a verifier can check
offline — byte-for-byte reproducible for identical inputs.

```bash
haql-45q --generate-keypair > keypair.txt
grep "^seed" keypair.txt | awk '{print $NF}' > seed.key

haql-45q demo_45q --no-open --attest --sign-key seed.key --bundle inspection.zip

haql-45q --verify cert-pack.json.attest.json --trust-key-hash <public_key_sha256>
```

`inspection.zip` contains `cert-pack.json`, its `.attest.json`, `credits.csv`,
`cert-pack.html`, and a `MANIFEST.json` with each member's sha256. Standalone
signing of an existing pack: `haql-45q --attest cert-pack.json --sign-key seed.key`.

## License

Proprietary. Requires a signed HAQL1 license token (see `--license-status`).
Free evaluation tier runs unlicensed; distribution builds should pass
`--require-license`.