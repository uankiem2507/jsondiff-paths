# jsondiff-paths

Structural diff for JSON documents. The tool walks both files, reports each
added, removed, retyped or changed value at its path, and can skip keys that
churn on every write.

```console
$ PYTHONPATH=src python -m jsondiff examples/cron-a.json examples/cron-b.json --ignore-keys ts
~ $.schedule.minute: "0" -> "15"
+ $.retries: 3
- $.legacy_queue: "nightly"
```

With `--fail-on-diff` the exit status is 1 when the documents differ, which
makes the command usable inside a cron job that guards deployed config.

## Quick start

```console
$ git clone https://github.com/uankiem2507/jsondiff-paths
$ cd jsondiff-paths
$ PYTHONPATH=src python -m jsondiff left.json right.json
```

No dependencies beyond the Python standard library; Python 3.10 or newer.

## How it works

`diff()` walks objects key by key and arrays index by index. Every reported
change carries a path (`$.jobs[2].retries`), a kind, and the two values that
were compared. Object keys are visited in sorted order, so output is stable
between runs and easy to diff again. `--ignore-keys` drops a key wherever it
appears, including inside nested objects and array elements.

| kind | meaning |
| --- | --- |
| `added` | key or index present only in the right document |
| `removed` | key or index present only in the left document |
| `type_changed` | same path, different JSON type |
| `value_changed` | same path and type, different value |

## Options

| flag | default | purpose |
| --- | --- | --- |
| `--ignore-keys KEYS` | none | comma separated keys, repeatable |
| `--format text\|json` | `text` | text lines or a JSON array of records |
| `--store PATH` | off | sqlite file that keeps a run history |
| `--fail-on-diff` | off | exit 1 when differences are found |

Exit codes: `0` clean run, `1` differences with `--fail-on-diff`, `2` an
unreadable file or malformed JSON.

## Run history

`--store` writes one row per comparison plus one row per change into a sqlite
file. `recent_runs()` reads the last entries back, which is handy when a cron
job compares generated configuration every night.

```console
$ PYTHONPATH=src python -m jsondiff a.json b.json --store history.db
$ sqlite3 history.db "select id, change_count from runs order by id desc limit 3"
```

## Development

```console
$ PYTHONPATH=src python -m unittest discover -s tests
```

## Limitations

Large arrays are compared index by index, so an inserted element shifts every
following index and shows up as a chain of changes. Ordering differences
inside arrays are reported, not normalised. Numbers are compared after JSON
parsing, so `1` and `1.0` are treated as equal.

Released under the MIT license; see LICENSE.
