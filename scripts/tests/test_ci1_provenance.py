"""Replay shared-head and stale-candidate races against the actual PR gate."""
import json
from pathlib import Path
import shutil
import subprocess
import textwrap
import unittest

from scripts.ci1_release import SUITES


class CandidateGate(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required to replay github-script")
    def test_shared_head(self):
        workflow = Path(__file__).resolve().parents[2] / ".github/workflows/required-ci-contract.yml"
        script = textwrap.dedent(workflow.read_text(encoding="utf-8").split("script: |\n", 1)[1])
        suites = {filename: list(checks.values()) for filename, checks in SUITES.values()}
        fixture = """
const assert = require('node:assert/strict');
const actions = {listWorkflowRunsForRepo: 'runs', listJobsForWorkflowRun: 'jobs'};
const pr = {number: 7, head: {sha:'head'}, base: {sha:'base'}, state:'open', merge_commit_sha:'merge'};
const context = {sha:'merge', payload:{pull_request:pr}};
const success = {status:'completed', conclusion:'success'};
const runs = Object.keys(suites).map((file,id)=>({...success, id, event:'pull_request',
  path:'.github/workflows/'+file+'.yml', head_sha:'head', display_title:'CI1 refs/pull/7/merge @ merge'}));
async function replay(mode) {
  let verdict;
  const core = {setFailed:()=>verdict='failed', info:s=>{
    if (s.startsWith('Waiting')) throw Error('waiting');
    if (s.startsWith('All mandatory')) verdict='passed';
  }};
  const github = {rest:{actions,pulls:{get:async()=>({data:mode==='stale'?{...pr,merge_commit_sha:'other'}:pr})}},
    paginate:async(kind,params)=>{
      if (kind==='jobs') return Object.values(suites)[params.run_id].map(name=>({...success,name}));
      const first = runs[0];
      const others = runs.slice(1);
      if (mode==='other-pr') return [...others,{...first,display_title:'CI1 refs/pull/8/merge @ merge'}];
      if (mode==='other-workflow') return [...others,{...first,path:'.github/workflows/ci1-release.yml'}];
      if (mode==='failed') return [...runs,{...first,id:99,conclusion:'failure'}];
      return runs;
    }};
  try { await gate(core,github,context); }
  catch (e) { if (e.message!=='waiting') throw e; return 'waiting'; }
  return verdict;
}
(async()=>{
  for (const [mode,want] of Object.entries({ok:'passed',stale:'failed',failed:'failed',
      'other-pr':'waiting','other-workflow':'waiting'})) assert.equal(await replay(mode),want,mode);
})().catch(e=>{console.error(e);process.exitCode=1});
"""
        subprocess.run(["node", "-"], check=True, timeout=10, text=True,
                       input="const suites=" + json.dumps(suites) + ";\n" +
                       "async function gate(core,github,context){\n" + script + "\n}\n" + fixture)
