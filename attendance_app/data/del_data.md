# lệnh xóa user trong database
## uv run python -c "import sqlite3; c=sqlite3.connect('data/faces.sqlite3'); c.execute('PRAGMA foreign_keys=ON'); r=c.execute('DELETE FROM employees WHERE employee_id=?', ('2cde651e-a7de-4912-a344-b4fc4a688c69',)); c.commit(); print('Deleted:', r.rowcount); c.close()"

# lệnh xóa toàn bộ access log local
## python -c "import sqlite3; c=sqlite3.connect('data/faces.sqlite3'); r=c.execute('DELETE FROM access_logs'); c.commit(); print('Deleted:', r.rowcount); c.close()"

# lệnh xóa toàn bộ enrollment đang chờ push lên BE (chỉ xóa hàng đợi local)
## python -c "import sqlite3; c=sqlite3.connect('data/faces.sqlite3'); r=c.execute('DELETE FROM registration_sync_queue'); c.commit(); print('Deleted:', r.rowcount); c.close()"
