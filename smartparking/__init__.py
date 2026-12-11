import pymysql

# 使用 PyMySQL 作为 MySQLdb 驱动，避免额外编译依赖
pymysql.install_as_MySQLdb()
