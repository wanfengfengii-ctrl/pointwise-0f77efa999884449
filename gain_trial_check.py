"""Run the original regression together with the gain trial business checks."""
import subprocess
import sys


CHECKS = (
    ['python3', '-B', 'check_project.py'],
    ['python3', '-B', 'gain_trial_fixture.py'],
    ['python3', '-B', 'gain_trial_scenario.py'],
)


def main():
    for command in CHECKS:
        print(f'RUN {" ".join(command)}', flush=True)
        completed = subprocess.run(command)
        if completed.returncode != 0:
            print(f'FAIL {" ".join(command)} exited {completed.returncode}', file=sys.stderr)
            return completed.returncode or 1
    print('GAIN TRIAL CHECK PASS')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
