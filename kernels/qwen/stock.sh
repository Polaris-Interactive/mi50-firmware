source env.sh
for task in sensor load new; do
    run_case ../phase4/build/bin/g9-gen "$task" "stock-$task"
done
