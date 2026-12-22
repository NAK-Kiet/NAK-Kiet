#!/usr/bin/env python3
"""Render a public GitHub profile snapshot; never publishes or uploads artifacts."""
import argparse
import collections
import datetime as dt
import json
import math
import os
from pathlib import Path
import re
import sys
import tempfile
import urllib.request
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

OWNER = "NAK-Kiet"
TEMPLATE = Path(__file__).with_name("lunar_template.svg")
ROOT = TEMPLATE.parent
COLORS = ["#64baff", "#6078e5", "#9daec5", "#f1d16c", "#b49aff", "#ff876e"]
CALENDAR = """
query($login:String!, $issues:String!) {
  user(login:$login) {
    contributionsCollection {
      totalCommitContributions
      contributionCalendar {
        totalContributions
        weeks { contributionDays { date contributionCount } }
      }
    }
  }
  search(query:$issues, type:ISSUE, first:1) { issueCount }
}
"""
REPOS = """
query($login:String!, $cursor:String) {
  user(login:$login) {
    repositories(first:25, after:$cursor, privacy:PUBLIC, isFork:false,
                 ownerAffiliations:[OWNER]) {
      pageInfo { hasNextPage endCursor }
      nodes {
        stargazerCount
        languages(first:100, orderBy:{field:SIZE, direction:DESC}) {
          totalSize edges { size node { name } }
          pageInfo { hasNextPage }
        }
      }
    }
  }
}
"""

def graphql(token, query, variables):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json",
                 "Accept": "application/vnd.github+json", "User-Agent": "NAK-Kiet-lunar-refresh"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=45) as response:
        payload=json.load(response)
    if payload.get("errors") or not payload.get("data"):
        # No partial or fabricated statistics. Avoid printing raw response/credentials.
        raise RuntimeError("GitHub GraphQL returned an error; existing dashboard retained.")
    return payload["data"]

def collect(token, today):
    data=graphql(token, CALENDAR, {"login": OWNER, "issues": f"author:{OWNER} is:issue is:public"})
    con=data["user"]["contributionsCollection"]
    cal=con["contributionCalendar"]
    dates={d["date"]:d["contributionCount"] for w in cal["weeks"] for d in w["contributionDays"]}
    recent=[(today-dt.timedelta(days=i)).isoformat() for i in range(6,0,-1)]
    if not all(d in dates for d in recent):
        raise ValueError("Calendar response missing one or more complete UTC days.")
    stars=0
    languages=collections.Counter()
    cursor=None
    while True:
        repo_page=graphql(token, REPOS, {"login": OWNER,"cursor":cursor})["user"]["repositories"]
        for repo in repo_page["nodes"]:
            stars += repo["stargazerCount"]
            lang=repo["languages"]
            if lang["pageInfo"]["hasNextPage"]:
                raise ValueError("Repository language listing truncated; existing dashboard retained.")
            edges=lang["edges"]
            if sum(e["size"] for e in edges) != lang["totalSize"]:
                raise ValueError("Language size mismatch; existing dashboard retained.")
            for edge in edges:
                languages[edge["node"]["name"]] += edge["size"]
        page=repo_page["pageInfo"]
        if not page["hasNextPage"]: break
        next_cursor=page["endCursor"]
        if not next_cursor or next_cursor == cursor:
            raise RuntimeError("Invalid pagination cursor")
        cursor=next_cursor
    return {"date": today.isoformat(), "total":cal["totalContributions"],
            "commits":con["totalCommitContributions"], "stars":stars,
            "issues":data["search"]["issueCount"], "languages":dict(languages),
            "days":[{"date":d,"count":dates[d]} for d in recent]}

def nonnegative(value):
    if isinstance(value,bool) or not isinstance(value,int) or value < 0:
        raise ValueError("Expected a nonnegative integer")
    return value

def short_number(n, limit=6):
    n=nonnegative(n)
    if len(str(n)) <= limit: return str(n)
    return f"{n/1000:.1f}k" if n < 1_000_000 else f"{n/1_000_000:.1f}m"

def short_name(name, limit=13):
    return name if len(name) <= limit else name[:limit-1] + "…"

def date_text(date, year=False):
    return f"{date.strftime('%b')} {date.day}" + (f", {date.year}" if year else "")

def render(snapshot, template):
    date=dt.date.fromisoformat(snapshot["date"])
    total,commits,stars,issues=[nonnegative(snapshot[k]) for k in ("total","commits","stars","issues")]
    values=sorted(((str(name),nonnegative(n)) for name,n in snapshot["languages"].items() if n),
                  key=lambda p:(-p[1],p[0]))
    grand=sum(n for _,n in values)
    display=values if len(values)<=6 else values[:5]+[("Other",sum(n for _,n in values[5:]))]
    pct=[(name, 100*n/grand) for name,n in display] if grand else []
    circumference=2*math.pi*50
    offset=0.0
    donut=[]
    legend=[]
    for i,(name,p) in enumerate(pct):
        width=circumference*p/100
        color=COLORS[i]
        donut.append(f'<circle cx="647" cy="197" r="50" fill="none" stroke="{color}" stroke-width="14" stroke-dasharray="{width:.4f} {circumference-width:.4f}" stroke-dashoffset="{-offset:.4f}"/>')
        offset+=width
        x=437+135*(i%3)
        y=283+20*(i//3)
        legend.append(f'<circle cx="{x}" cy="{y}" r="3.7" fill="{color}"/><text class="txt" x="{x+9}" y="{y+4}" font-size="11">{escape(short_name(name, 11))}</text><text class="mono" x="{x+115}" y="{y+4}" text-anchor="end" font-size="11">{p:.2f}%</text>')
    if not donut:
        donut.append('<circle cx="647" cy="197" r="50" fill="none" stroke="#395b7d" stroke-width="14"/>')
    days=[(dt.date.fromisoformat(d["date"]),nonnegative(d["count"])) for d in snapshot["days"]]
    expected=[date-dt.timedelta(days=i) for i in range(6,0,-1)]
    if [d for d,_ in days]!=expected: raise ValueError("Expected six contiguous completed UTC days")
    peak=max(1,max(n for _,n in days))
    timeline=[]
    for i,(d,n) in enumerate(days):
        x=30+i*135
        center=x+62
        height=37*n/peak
        timeline.append(f'<text class="mono" x="{center}" y="368" text-anchor="middle" font-size="11">{short_number(n)}</text><rect x="{x}" y="374" width="125" height="37" rx="2" fill="#123049" opacity=".7"/>')
        if n:
            timeline.append(f'<rect x="{x}" y="{411-height:.2f}" width="125" height="{height:.2f}" rx="2" fill="url(#bars)"/>')
        timeline.append(f'<text class="mono" x="{center}" y="427" text-anchor="middle" font-size="11">{d.day}</text>')
    first,last=days[0][0],days[-1][0]
    period=f"{date_text(first)}–{last.day}" if first.month==last.month else f"{date_text(first)} – {date_text(last)}"
    desc=(f"GitHub snapshot {date.isoformat()} UTC: {total} visible contributions over the last year, "
          f"{commits} visible commit contributions over the last year, {stars} stars on owned public non-fork repositories, "
          f"{issues} public issues authored. Language bytes across owned public non-fork repositories: "
          +(", ".join(f"{n} {p:.2f}%" for n,p in pct) or "none")
          +". Last six complete UTC days: "+", ".join(f"{d.isoformat()}: {n}" for d,n in days)
          +". Moving satellite and scanning light are decorative. Journal check-ins may be automated.")
    replacements={
        "DESC":escape(desc), "MONTH":date.strftime("%B %Y"),
        "TOTAL":short_number(total,5), "COMMITS":short_number(commits), "STARS":short_number(stars),
        "ISSUES":short_number(issues), "DONUT":"\n".join(donut), "LEGEND":"\n".join(legend),
        "TOP_LANG":escape(short_name(pct[0][0].upper()) if pct else "NO DATA"),
        "TOP_PCT":f"{pct[0][1]:.0f}%" if pct else "—", "RANGE":period,
        "TIMELINE":"\n".join(timeline), "DATE":date_text(date,year=True)
    }
    svg=template
    for key,v in replacements.items():
        marker="{{"+key+"}}"
        if svg.count(marker)!=1: raise ValueError("Missing or duplicate template marker: "+key)
        svg=svg.replace(marker,v)
    if re.search(r"\{\{[A-Z_]+\}\}",svg): raise ValueError("Unresolved template marker")
    ET.fromstring(svg)
    return svg.rstrip()+"\n"

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--fixture",type=Path,help="Offline fixture for tests; not used in workflow")
    p.add_argument("--output",type=Path,default=ROOT/"lunar-mission-control.svg")
    p.add_argument("--dry-run",action="store_true",help="Fetch and render but do not write output")
    args=p.parse_args()
    if args.fixture:
        snapshot=json.loads(args.fixture.read_text(encoding="utf-8"))
    else:
        token=os.environ.get("GITHUB_TOKEN")
        if not token: raise ValueError("GITHUB_TOKEN is required")
        snapshot=collect(token,dt.datetime.now(dt.timezone.utc).date())
    svg=render(snapshot,TEMPLATE.read_text(encoding="utf-8"))
    if not args.dry_run:
        args.output.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=args.output.parent,delete=False) as f:
            f.write(svg)
            temp=Path(f.name)
        try:
            os.replace(temp,args.output)
        finally:
            temp.unlink(missing_ok=True)
    print("SVG validated. "+("Dry run; no output changed." if args.dry_run else "Snapshot generated."))

if __name__=="__main__":
    try:
        main()
    except Exception as e:
        print(f"Refresh failed ({type(e).__name__}); existing dashboard retained.",file=sys.stderr)
        sys.exit(1)
