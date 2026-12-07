"""探测强智教务系统的教室查询接口：未登录是否可达、路径是否存在。"""
import requests

BASE = "https://inquiry.ecust.edu.cn"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

CANDIDATES = [
    "/jsxsd/framework/main.jsp",
    "/jsxsd/framework/xsMain.jsp",
    "/jsxsd/kbcx/kbxx_classroom",
    "/jsxsd/kbcx/queryClassroom",
    "/jsxsd/kbcx/kbxx_classroom_ifr",
    "/jsxsd/kbcx/queryCourseByClassroom",
    "/jsxsd/kbcx/xskbcx",
    "/jsxsd/verifycode.servlet",
    "/jsxsd/jsxsd_js/kbcx/kbxx_classroom.js",
]

s = requests.Session()
s.headers.update({"User-Agent": UA, "Referer": BASE + "/jsxsd/"})
s.get(BASE + "/jsxsd/", timeout=20)

for path in CANDIDATES:
    try:
        r = s.get(BASE + path, timeout=20, allow_redirects=False)
        body = r.content.decode("gb18030", errors="replace")
        snippet = " ".join(body.split())[:180]
        print(f"[{r.status_code}] len={len(r.content):>6} {path}")
        print(f"      loc={r.headers.get('Location')} type={r.headers.get('Content-Type')}")
        if snippet:
            print(f"      {snippet}")
    except Exception as e:
        print(f"[ERR] {path} -> {e}")
