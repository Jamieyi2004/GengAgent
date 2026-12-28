"""只访问显式附件、获准公开网址与书目服务。输出不带裁判答案。"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import re
import socket
import time
import unicodedata
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path
from urllib.parse import quote, urljoin, urlsplit

import httpx
import pymupdf as fitz
from bs4 import BeautifulSoup

from tables import audit, feasibility

ROOT = Path(__file__).resolve().parent


def encode(v):
    return json.dumps(v, ensure_ascii=False, sort_keys=True)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def save(path, value):
    tmp = path.with_suffix(".writing")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf8")
    tmp.replace(path)


def load(path):
    return json.loads(path.read_text(encoding="utf8"))


class Miss(Exception):
    def __init__(self, kind, detail):
        self.kind = kind
        super().__init__(detail)


def fetch(url):
    for _ in range(5):
        u = urlsplit(url)
        if (
            u.scheme != "https"
            or not u.hostname
            or u.username
            or u.password
            or u.port not in (None, 443)
        ):
            raise Miss("受限", "仅允许公开 HTTPS")
        for addr in socket.getaddrinfo(u.hostname, 443, type=socket.SOCK_STREAM):
            if not ipaddress.ip_address(addr[4][0]).is_global:
                raise Miss("受限", "非公开地址")
        with httpx.stream(
            "GET",
            url,
            timeout=15,
            headers={
                "User-Agent": (
                    "GengCourse/1.0 " + os.getenv("CROSSREF_MAILTO", "")
                ).strip()
            },
        ) as r:
            if r.is_redirect:
                url = urljoin(url, r.headers["location"])
                continue
            if r.status_code == 404:
                raise Miss("未命中", url + " HTTP 404")
            if r.status_code in (401, 403, 451):
                raise Miss("受限", url + " 权限或访问限制")
            r.raise_for_status()
            data = bytearray()
            for part in r.iter_bytes():
                data.extend(part)
                if len(data) > 20000000:
                    raise Miss("受限", "文件超过 20 MB")
            return bytes(data), url
    raise Miss("受限", "重定向过多")


def norm(x):
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", str(x)).casefold())


def fields(record, a):
    matches = []
    conflicts = []
    unknown = []
    for k in ("doi", "arxiv", "title", "authors", "year", "venue"):
        if not a.get(k):
            continue
        want = norm(a[k])
        actual = record.get(k)
        if not actual:
            unknown.append(k)
            continue
        if k == "authors":
            same = all(any(norm(n) in norm(person) for person in actual) for n in a[k])
        elif k == "doi":
            same = str(a[k]).casefold() == str(actual).casefold()
        elif k == "year":
            same = str(a[k]) in map(str, actual)
        elif k == "arxiv":
            same = a[k] == actual or ("v" not in a[k] and actual.split("v")[0] == a[k])
        else:
            same = want == norm(actual)
        (matches if same else conflicts).append(k)
    return dict(record, 相符=matches, 需核对=conflicts, 未知=unknown)


def bibliography(a, request):
    if a.get("arxiv"):
        aid = a["arxiv"]
        if not re.fullmatch(r"(?:\d{4}\.\d{4,5}|[\w.-]+/\d{7})(?:v\d+)?", aid):
            raise ValueError("无效 arXiv ID")
        url = "https://arxiv.org/abs/" + aid
        data, url = request(url)
        soup = BeautifulSoup(data, "html.parser")

        def meta(k):
            return [
                v.get("content")
                for v in soup.find_all("meta", attrs={"name": "citation_" + k})
            ]

        if not meta("title"):
            raise Miss("解析失败", "未读到 arXiv 题录")
        version = soup.select_one(".submission-history")
        year = meta("date") or meta("publication_date")
        candidates = [
            fields(
                dict(
                    title=meta("title")[0],
                    authors=meta("author"),
                    arxiv=aid,
                    year=[x[:4] for x in year],
                    url=url,
                    版本历史=version.get_text(" ", strip=True) if version else "未读到",
                    作者备注=(
                        soup.select_one(".comments").get_text(" ", strip=True)
                        if soup.select_one(".comments")
                        else ""
                    ),
                ),
                a,
            )
        ]
    else:
        base = "https://api.crossref.org/works"
        if a.get("doi"):
            doi = re.sub(r"^https?://(?:dx\.)?doi.org/", "", a["doi"], flags=re.I)
            if not re.fullmatch(r"10\.\d{4,9}/\S+", doi):
                raise ValueError("DOI 格式无效")
            url = base + "/" + quote(doi, safe="/")
            a = {**a, "doi": doi}
        else:
            par = {"rows": 5}
            if a.get("title"):
                par["query.title"] = a["title"]
            if a.get("authors"):
                par["query.author"] = " ".join(a["authors"])
            if a.get("venue"):
                par["query.container-title"] = a["venue"]
            if len(par) == 1:
                raise ValueError("需要标题、作者、会议或标识符")
            if a.get("year"):
                par["filter"] = (
                    f"from-pub-date:{a['year'] - 1},until-pub-date:{a['year'] + 1}"
                )
            url = str(httpx.URL(base, params=par))
        data, url = request(url)
        msg = json.loads(data)["message"]
        candidates = []
        for x in [msg] if a.get("doi") else msg.get("items", []):
            years = sorted(
                {
                    x[k]["date-parts"][0][0]
                    for k in ("published", "published-online", "published-print")
                    if x.get(k) and x[k]["date-parts"][0][0]
                }
            )
            title = " ".join(x.get("title", []))
            candidates.append(
                fields(
                    dict(
                        doi=x["DOI"],
                        title=title,
                        year=years,
                        发布日期=x.get("published", {}).get("date-parts"),
                        venue=" ".join(x.get("container-title", [])),
                        authors=[
                            " ".join(
                                v.get(n, "") for n in ("given", "family", "name")
                            ).strip()
                            for v in x.get("author", [])
                        ],
                        url="https://doi.org/" + x["DOI"],
                        出版关系=x.get("update-to", []),
                        相关版本=x.get("relation", {}),
                        题名相似度=round(
                            SequenceMatcher(
                                None, norm(title), norm(a["title"])
                            ).ratio(),
                            3,
                        )
                        if a.get("title")
                        else None,
                    ),
                    a,
                )
            )
    if not candidates:
        raise Miss("未命中", url + " 无候选")
    return url, dict(
        候选=candidates,
        范围="单条标识符或前五候选，差异可能来自译名、转写或版本。题录不能证明正文结论。",
    )


def doc_lines(data, ext):
    if data[:5] == b"%PDF-" or ext == ".pdf":
        with fitz.open(stream=data, filetype="pdf") as doc:
            if doc.needs_pass:
                raise Miss("受限", "PDF 受密码保护")
            for i, p in enumerate(doc, 1):
                lines = p.get_text(sort=True).splitlines()
                label = next(
                    (
                        s.strip()
                        for s in lines[:2] + lines[-2:]
                        if re.fullmatch(r"\s*(?:第\s*)?\d{1,5}\s*(?:页)?\s*", s)
                    ),
                    None,
                )
                yield i, label, lines
    elif ext in (".txt", ".md", ".json"):
        yield 1, None, data.decode("utf-8-sig").splitlines()
    else:
        soup = BeautifulSoup(data, "html.parser")
        for node in soup.select("script,style,nav,footer,noscript"):
            node.decompose()
        section = ""
        lines = []
        for node in soup.select("h1,h2,h3,h4,p,tr,li,blockquote,pre"):
            text = node.get_text(" ", strip=True)
            if node.name.startswith("h"):
                section = text[:120]
            if text:
                lines.append(f"〔{section}〕 {text}")
        if not lines:
            lines = soup.get_text("\n", strip=True).splitlines()
        yield 1, None, lines


def read(data, ext, a):
    query = a.get("query", "")
    context = a.get("context", 2)
    chunks = []
    blank = []
    checked = []
    hits = 0
    for p, label, lines in doc_lines(data, ext):
        if a.get("page") and p != a["page"]:
            continue
        checked.append(p)
        if not "".join(lines).strip():
            blank.append(p)
            continue
        for i, s in enumerate(lines):
            if query and norm(query) not in norm(s):
                continue
            if not query and i != a.get("line", 1) - 1:
                continue
            hits += 1
            if len(chunks) >= 6:
                continue
            lo = max(0, i - context) if query else i
            hi = min(len(lines), i + context + 1 if query else i + 40)
            text = "\n".join(f"L{j + 1} {lines[j]}" for j in range(lo, hi))
            pos = f"物理页 {p} " if ext == ".pdf" or data[:5] == b"%PDF-" else ""
            if label:
                pos += "印刷页候选 " + label + " "
            offset = a.get("offset", 0)
            pos += f"L{lo + 1}–{hi}"
            if len(text) > 2400:
                pos += f" 字符 {offset + 1}–{min(len(text), offset + 2400)}"
            if offset < len(text):
                chunks.append(dict(位置=pos, 摘录=text[offset : offset + 2400]))
    if not checked:
        raise Miss("未命中", "指定页不在文档范围")
    if not chunks:
        raise Miss(
            "需OCR" if blank else "未命中",
            f"检索页 {checked[:20]}，无匹配片段，空白或扫描页 {blank[:20]}。不能据此认定未涉及",
        )
    return "；".join(c["位置"] for c in chunks), dict(
        片段=chunks, 命中数=hits, 无文本页=blank, 限制="未做 OCR；表格若错位请索取源表"
    )


class Investigation:
    def __init__(
        self,
        folder,
        question=None,
        budget=10,
        offline=False,
        blind=False,
        provider=None,
    ):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.path = self.folder / "state.json"
        self.remaining = budget
        self.provider = provider
        if self.path.exists():
            self.state = load(self.path)
            if question and question != self.state["question"]:
                raise ValueError("续查不能覆盖原问题")
            if self.state["blind"] != blind:
                raise ValueError("不同模式的状态不能混用")
        else:
            if not question:
                raise ValueError("调查 ID 不存在")
            self.state = dict(
                question=question,
                blind=blind,
                materials={},
                evidence={},
                attempts=[],
                reports=[],
                claims=[question],
                gaps=[],
                cache={},
                urls=[],
            )
        self.offline = offline or blind
        self.start = len(self.state["attempts"])
        self.new = []

    def checkpoint(self):
        save(self.path, self.state)

    def attach(self, src, alias=None):
        src = Path(src)
        if not src.is_file() or src.suffix.lower() not in (
            ".pdf",
            ".md",
            ".txt",
            ".csv",
            ".xlsx",
            ".json",
        ):
            raise ValueError("请提供 PDF、MD、TXT、JSON、CSV 或 XLSX 文件")
        if src.stat().st_size > 20000000:
            raise ValueError("文件超过 20 MB")
        name = alias or src.name
        content = src.read_bytes()
        key = sha(content)
        local = "files/" + key + src.suffix.lower()
        dest = self.folder / local
        dest.parent.mkdir(exist_ok=True)
        if not dest.exists():
            dest.write_bytes(content)
        self.state["materials"][name] = dict(path=local, sha256=key)
        self.new.append(name)
        self.checkpoint()

    def web(self, url):
        if self.offline:
            raise Miss("受限", "本次禁用联网")
        for i in range(2):
            try:
                data, final = fetch(url)
                break
            except (
                httpx.TimeoutException,
                httpx.TransportError,
                httpx.HTTPStatusError,
                socket.gaierror,
            ) as e:
                kind = "超时" if isinstance(e, httpx.TimeoutException) else "服务错误"
                self.state["attempts"].append(
                    dict(
                        tool="HTTP", at=now(), url=url, status=kind, error=str(e)[:250]
                    )
                )
                if (
                    i
                    or isinstance(e, httpx.HTTPStatusError)
                    and e.response.status_code not in (429, 500, 502, 503, 504)
                ):
                    raise Miss(kind, str(e)[:250])
                time.sleep(0.35)
        key = sha(data)
        self.remote = dict(
            url=final,
            sha256=key,
            path="files/" + key + (".pdf" if data.startswith(b"%PDF") else ".txt"),
        )
        dest = self.folder / self.remote["path"]
        dest.parent.mkdir(exist_ok=True)
        dest.write_bytes(data)
        return data, final

    def perform(self, tool, a, src):
        if tool == "bibliography":
            if self.provider:
                row = self.provider(a)
                catalog = ROOT / "benchmark/materials/catalog.json"
                path = "files/catalog.json"
                (self.folder / "files").mkdir(exist_ok=True)
                (self.folder / path).write_bytes(catalog.read_bytes())
                self.remote = dict(path=path, sha256=sha(catalog.read_bytes()))
                return row
            url, out = bibliography(a, self.web)
            return url, "候选记录 / 版本关系", out
        if tool == "timeline":
            if self.state["blind"]:
                raise Miss("受限", "盲测不提供策展库")
            cards = load(ROOT / "cases.json")
            c = cards[a["case"]]
            until = a.get("as_of", "2026-12-28")
            datetime.strptime(until, "%Y-%m-%d")
            records = [x for x in c["来源"] if x["日期"] <= until]
            if not records:
                raise Miss("未命中", "该日期以前没有收录")
            return (
                "cases.json",
                a["case"] + " 截至 " + until,
                {"来源": records, "类型": "教学线索，不能证明其他论文", "截止": until},
            )
        if tool == "audit_table" and a["op"] == "feasibility":
            return (
                "调查输入及指定参数",
                f"n={a['n']} × {a.get('runs', 1)} 次，报告 {a['percent']}%",
                feasibility(a["n"], a.get("runs", 1), a["percent"]),
            )
        if not src and tool == "read_document" and a.get("file") in self.state["urls"]:
            data, url = self.web(a["file"])
            loc, out = read(data, ".html", a)
            return url, loc, out
        if not src:
            raise Miss("未提供", "没有这个获准的附件或 URL")
        path = self.folder / src["path"]
        if sha(path.read_bytes()) != src["sha256"]:
            raise Miss("受限", "快照已改变")
        if tool == "read_document":
            if path.suffix in (".csv", ".xlsx"):
                raise ValueError("数表请用 audit_table")
            loc, out = read(path.read_bytes(), path.suffix, a)
        elif tool == "audit_table":
            if path.suffix not in (".csv", ".xlsx"):
                raise ValueError("仅接受 CSV/XLSX")
            loc, out = audit(path, a)
        else:
            raise ValueError("未注册工具")
        return a["file"], loc, out

    def take(self, tool, **a):
        if self.remaining <= 0:
            raise Miss("预算耗尽", "请结束")
        self.remaining -= 1
        self.remote = None
        src = self.state["materials"].get(a.get("file", ""))
        version = src or (
            sha((ROOT / "cases.json").read_bytes())
            if tool == "timeline" and not self.state["blind"]
            else len(self.state["reports"])
            if tool == "bibliography" or a.get("file") in self.state["urls"]
            else "参数"
        )
        key = sha(encode([tool, a, version]).encode())
        log = dict(
            tool=tool,
            args=a,
            at=now(),
            claims=self.state["claims"],
            gaps=self.state["gaps"],
        )
        try:
            if key in self.state["cache"]:
                eid = self.state["cache"][key]
                log.update(status="缓存", id=eid)
            else:
                title, loc, obs = self.perform(tool, a, src)
                eid = f"E{len(self.state['evidence']) + 1:02d}"
                row = dict(
                    id=eid,
                    type=tool,
                    title=title,
                    location=loc,
                    at=log["at"],
                    action=a,
                    observation=obs,
                )
                if self.remote or src:
                    row.update(self.remote or src)
                if tool == "timeline":
                    row["sha256"] = version
                    row["path"] = "files/" + version + ".json"
                    (self.folder / "files").mkdir(exist_ok=True)
                    (self.folder / row["path"]).write_bytes(
                        (ROOT / "cases.json").read_bytes()
                    )
                self.state["evidence"][eid] = row
                self.state["cache"][key] = eid
                log.update(status="成功", id=eid)
            return self.state["evidence"][eid]
        except Exception as e:
            log.update(
                status=e.kind if isinstance(e, Miss) else "参数或解析失败",
                error=str(e)[:300],
            )
            return dict(status=log["status"], error=log["error"])
        finally:
            self.state["attempts"].append(log)
            self.checkpoint()
