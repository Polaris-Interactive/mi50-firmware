source env.sh
python3 build.py
IMPACT_BATCH=1 run_case ./impact rank "$1" < "$1.plan"
