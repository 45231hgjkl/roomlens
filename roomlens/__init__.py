"""roomlens —— ECUST 教室信息采集与查询。

模块划分：
    config   配置与路径
    models   数据模型
    store    SQLite 存储层
    parser   强智页面解析（下拉 / 占用网格）
    qz_login 登录（验证码、cookie 复用）
    qz_client 教务客户端（基础数据 + 教室占用）
    crawler  抓取编排
    mockdata 离线演示数据
    api      FastAPI 查询接口
"""

__version__ = "0.1.0"
__all__ = ["__version__"]
