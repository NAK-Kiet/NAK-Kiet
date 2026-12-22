import copy, datetime as dt, importlib.util, json, pathlib, subprocess, sys, tempfile, unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET
ROOT=pathlib.Path(__file__).resolve().parent
SCRIPT=ROOT/"lunar_refresh.py"
spec=importlib.util.spec_from_file_location("refresh",SCRIPT)
m=importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
FIXTURE=ROOT/"lunar_fixture.json"
fixture=json.loads(FIXTURE.read_text())
template=m.TEMPLATE.read_text()
NS={"svg":"http://www.w3.org/2000/svg"}

class TestLunar(unittest.TestCase):
    def test_original_design(self):
        svg=m.render(fixture,template)
        root=ET.fromstring(svg)
        self.assertEqual(root.attrib["viewBox"],"0 0 860 470")
        self.assertIn("185",svg)
        self.assertIn("85.06%",svg)
        self.assertIn("class=\"orbit-motion\"",svg)
        self.assertIn("class=\"scan\"",svg)
        self.assertIn("prefers-reduced-motion",svg)
        self.assertIn("Dec 14–19",svg)
        self.assertNotIn("{{",svg)

    def test_empty_languages_and_days(self):
        data=copy.deepcopy(fixture)
        data["languages"]={}
        for d in data["days"]: d["count"]=0
        svg=m.render(data,template)
        self.assertIn("NO DATA",svg)
        self.assertNotIn('fill="url(#bars)"',svg)
        ET.fromstring(svg)

    def test_escape_and_other(self):
        data=copy.deepcopy(fixture)
        data["languages"]={"A<&":20,"B":19,"C":18,"D":17,"E":16,"F":15,"G":14}
        svg=m.render(data,template)
        self.assertIn("A&lt;&amp;",svg)
        self.assertIn("Other",svg)
        ET.fromstring(svg)

    def test_invalid_period(self):
        data=copy.deepcopy(fixture)
        data["days"][0]["date"]="2026-12-01"
        with self.assertRaises(ValueError): m.render(data,template)

    def test_paginated_collection(self):
        calendar={"user":{"contributionsCollection":{"totalCommitContributions":70,
                  "contributionCalendar":{"totalContributions":185,"weeks":[{"contributionDays":[
                  {"date":d["date"],"contributionCount":d["count"]} for d in fixture["days"]]}]}}},
                  "search":{"issueCount":7}}
        def repo_page(stars, size, next_page):
            return {"user":{"repositories":{"nodes":[{"stargazerCount":stars,
                      "languages":{"totalSize":size,"edges":[{"node":{"name":"Python"},"size":size}],
                      "pageInfo":{"hasNextPage":False}}}],
                      "pageInfo":{"hasNextPage":next_page,"endCursor":"page2" if next_page else None}}}}
        with patch.object(m,"graphql",side_effect=[calendar,repo_page(2,5,True),repo_page(3,11,False)]) as g:
            data=m.collect("test-token",dt.date(2026,12,20))
            self.assertEqual(data["stars"],5)
            self.assertEqual(data["languages"],{"Python":16})
            self.assertEqual(g.call_args_list[-1].args[2]["cursor"],"page2")

    def test_dry_run_and_failed_fixture_preserve_output(self):
        with tempfile.TemporaryDirectory() as td:
            out=pathlib.Path(td)/"dashboard.svg"
            out.write_text("existing dashboard")
            subprocess.run([sys.executable,str(SCRIPT),"--fixture",str(FIXTURE),"--output",str(out),"--dry-run"],check=True)
            self.assertEqual(out.read_text(),"existing dashboard")
            bad=pathlib.Path(td)/"bad.json"
            bad.write_text("{}")
            res=subprocess.run([sys.executable,str(SCRIPT),"--fixture",str(bad),"--output",str(out)],capture_output=True)
            self.assertNotEqual(res.returncode,0)
            self.assertEqual(out.read_text(),"existing dashboard")

    def test_cli_writes_valid_svg(self):
        with tempfile.TemporaryDirectory() as td:
            out=pathlib.Path(td)/"dashboard.svg"
            subprocess.run([sys.executable,str(SCRIPT),"--fixture",str(FIXTURE),"--output",str(out)],check=True)
            self.assertEqual(ET.parse(out).getroot().attrib["viewBox"],"0 0 860 470")

if __name__=="__main__": unittest.main()
