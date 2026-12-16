# Acceptance Criteria

## Functional Criteria

| # | Criterion | Verification |
|---|-----------|--------------|
| AC-01 | Counts immediate subdirectories of a bucket | `python3 scripts/count_obs_directories.py --bucket <bucket>` prints a single non-negative integer matching `hcloud OBS ls obs://<bucket>/ -d` "Folder number: N" |
| AC-02 | Counts subdirectories under a prefix | `--prefix <prefix>` restricts the count to directories directly under that prefix |
| AC-03 | Recursive counting works | `--recursive` returns the total directory count across all nesting levels |
| AC-04 | Empty bucket returns 0 | A bucket with no objects returns `0` |
| AC-05 | Only the count is returned | Output is a single integer with no surrounding text |
| AC-06 | SDK fallback works | `--executor sdk` returns the same immediate count as the CLI path |
| AC-07 | Read-only guarantee | No create/update/delete operation is invoked by this skill |

## Markdown Output Criteria

| # | Criterion | Verification |
|---|-----------|--------------|
| AC-M1 | New flags documented and accepted | `python3 scripts/count_obs_directories.py --help` exits 0 and lists `--format {count,md}` and `--output` |
| AC-M2 | Default behavior unchanged | `--bucket <bucket>` (no `--format`) still prints one integer and nothing else on stdout; exit code unchanged |
| AC-M3 | `md` writes the default-named report | `--bucket <bucket> --format md` creates `obs_dir_count_<region>_<timestamp>.md` in the current directory (timestamp `YYYYMMDD_HHMMSS`) and prints exactly one line with its path |
| AC-M4 | Report fields complete | The `.md` contains a `项目`/`值` table with 桶名 / 前缀 / 统计模式 / 目录数量 / Region / 统计时间, plus an explanation section; table rows and header separator are intact |
| AC-M5 | `--output` path honored, parents created | `--format md --output <nested>/<name>.md` writes to that exact path and creates missing parent directories |
| AC-M6 | Write failure is clean | When the output path cannot be created/written: Chinese error on stderr, exit 1, no `.md` and no `.tmp` residue left behind |
| AC-M7 | Count stays identical in `md` mode | The 目录数量 value equals the integer the same command prints in `count` mode, for `--prefix` / `--recursive` / `--executor sdk` combinations |
| AC-M8 | 统计模式 consistently reflects the flags | `统计模式` is `immediate` without `--recursive` and `recursive` with `--recursive`, including `--executor sdk` / `--executor cli --recursive` |
| AC-M9 | Zero OBS writes | `md` mode performs the same read-only listing as `count` mode; no bucket/object create, modify or delete call is made |
| AC-M10 | No new dependency | The report rendering/writing uses the Python standard library only; `huaweicloudsdkobs` remains the sole optional package (SDK path) |

## Security Criteria

| # | Criterion | Verification |
|---|-----------|--------------|
| AC-S1 | No AK/SK hardcoded in skill files | grep for `AK=`, `SK=`, `access.key=`, `secret.key=` on the skill directory returns nothing |
| AC-S2 | No KooCLI `configure set` credential command | SKILL.md and references never include KooCLI `configure set` with credential flags |
| AC-S3 | Least-privilege IAM policy | `references/iam-policies.md` grants only `obs:bucket:ListBucket` and `obs:object:List` |
| AC-S4 | No cross-skill calls | SKILL.md does not reference other skill names |

## Quality Criteria

| # | Criterion | Verification |
|---|-----------|--------------|
| AC-Q1 | SKILL.md follows the Huawei Cloud Skill Specification | `bash scripts/validate-skill.sh <skill-path>` passes with zero Critical failures |
| AC-Q2 | Script runs without syntax errors | `python3 scripts/count_obs_directories.py --help` exits 0 |
| AC-Q3 | SKILL.md <= 500 lines, total files <= 30 | `wc -l SKILL.md` reports line count; `find . -type f` reports file count |
