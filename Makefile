.PHONY: install dev test test-all lint lint-fix clean

install:
	pip install .

dev:
	pip install -e ".[dev]"

test:
	python -m unittest discover -s tests -v

test-all:
	python -c "import os, subprocess, sys; env = dict(os.environ, CLAUSE_RUN_LIVE_TESTS='1'); sys.exit(subprocess.call([sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-v'], env=env))"

lint:
	ruff check clause/ tests/

lint-fix:
	ruff check --fix clause/ tests/

clean:
	python -c "import pathlib, shutil; [shutil.rmtree(p, ignore_errors=True) for pat in ('dist','build','*.egg-info','.pytest_cache','.ruff_cache','htmlcov','**/__pycache__') for p in pathlib.Path('.').glob(pat)]; [p.unlink(missing_ok=True) for pat in ('.coverage','**/*.pyc') for p in pathlib.Path('.').glob(pat)]"
