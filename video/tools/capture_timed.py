import sys, time, subprocess, json, os
cmd = sys.argv[2:]; out = sys.argv[1]
t0 = time.time(); rows = []
env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", env=env)
for line in p.stdout:
    rows.append([round(time.time() - t0, 2), line.rstrip("\n")])
    json.dump({"cmd": cmd, "rows": rows}, open(out, "w"))
p.wait(); rows.append([round(time.time() - t0, 2), None])
json.dump({"cmd": cmd, "rows": rows, "exit": p.returncode}, open(out, "w"))
