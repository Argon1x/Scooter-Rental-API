import argparse
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from contextlib import contextmanager
from pathlib import Path

from ci.database import temporary_database


ROOT = Path(__file__).resolve().parents[1]
IMAGE = "postgres:18.7-alpine"


@contextmanager
def server(local):
    if local:
        yield os.environ["TEST_POSTGRES_URL"]
    else:
        from testcontainers.postgres import PostgresContainer

        with PostgresContainer(IMAGE, driver="psycopg2") as pg:
            yield pg.get_connection_url()


def write_error(report, text):
    suite = ET.Element("testsuite", name="postgres", tests="1", failures="0", errors="1", skipped="0")
    case = ET.SubElement(suite, "testcase", classname="ci", name="prepare_postgresql")
    ET.SubElement(case, "error", message=text)
    ET.ElementTree(suite).write(report, encoding="utf-8", xml_declaration=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("suite", choices=["integration", "artifact"])
    parser.add_argument("--local-postgres", action="store_true", help="use a disposable local PostgreSQL 18 server")
    args = parser.parse_args()
    report = ROOT / "reports" / f"{args.suite}.xml"
    report.parent.mkdir(exist_ok=True)
    report.unlink(missing_ok=True)
    setup_report = report.with_name(report.stem + "-setup.xml")
    setup_report.unlink(missing_ok=True)
    targets = ["tests", "--ignore=tests/unit"] if args.suite == "integration" else ["ci/smoke.py"]
    try:
        with server(args.local_postgres) as pg, temporary_database(pg) as url:
            env = dict(os.environ, DATABASE_URL=url, TEST_POSTGRES_URL=url)
            ret = subprocess.run(
                [sys.executable, "-m", "pytest", "-q", *targets, f"--junitxml={report}"],
                cwd=ROOT, env=env,
            ).returncode
            if ret:
                if not report.exists():
                    write_error(report, f"pytest exited with code {ret} before writing its report")
                return ret
            cases = ET.parse(report).findall(".//testcase")
            if not cases or any(case.find("skipped") is not None for case in cases):
                raise RuntimeError("The mandatory suite was empty or had skipped tests")
    except Exception as exc:
        print(f"PostgreSQL check failed: {exc}", file=sys.stderr)
        target = setup_report if report.exists() else report
        write_error(target, str(exc))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
