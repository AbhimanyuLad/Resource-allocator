"""Resource Exchange Django project."""

import pymysql

# mysqlclient's native DLL is blocked by the Windows Application Control
# policy on this machine, so use the pure-Python PyMySQL driver instead.
pymysql.install_as_MySQLdb()
