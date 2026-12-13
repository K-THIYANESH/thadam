#!/usr/bin/env python3
"""Generate deterministic SimuSocial fixtures. Ground truth is stored separately."""
import json, random, hashlib
from pathlib import Path
from datetime import datetime, timezone, timedelta
ROOT=Path(__file__).resolve().parents[1]; SYN=ROOT/'data'/'synthetic'; EVAL=ROOT/'data'/'evaluation'
SCENARIOS=[
('Authentic video with a truthful claim','A verified public safety briefing was published by the city emergency office.',{'media':'AUTHENTIC_FIXTURE','claim':'SUPPORTED'}),
('Manipulated video with a false claim','A fabricated clip falsely claims the central bridge has collapsed.',{'media':'MANIPULATED_FIXTURE','claim':'CONTRADICTED'}),
('Authentic video with misleading caption','Authentic footage is paired with a caption claiming a different location.',{'media':'AUTHENTIC_FIXTURE','claim':'CONTRADICTED'}),
('Manipulated audio with a truthful claim','An edited voice recording accompanies a statement independently documented elsewhere.',{'media':'AUTHENTICITY_UNDETERMINED','claim':'SUPPORTED'}),
('Authentic but outdated footage','A real storm video from a prior year is presented as current.',{'media':'AUTHENTIC_FIXTURE','claim':'OUTDATED_CONTEXT'}),
('Synthetic video with insufficient claim evidence','A synthetic-looking clip makes a claim for which no reliable evidence is available.',{'media':'SYNTHETIC_FIXTURE','claim':'INSUFFICIENT_EVIDENCE'}),
('Reposted old footage falsely presented as recent','An older incident recording is recirculated as breaking news.',{'media':'AUTHENTIC_FIXTURE','claim':'OUTDATED_CONTEXT'}),
('Misleading translated transcript','A translated caption changes the meaning of a documented statement.',{'media':'AUTHENTICITY_UNDETERMINED','claim':'CONTRADICTED'}),
('Manipulated video with coordinated amplification','A manipulated clip spreads through a concentrated repost cluster.',{'media':'MANIPULATED_FIXTURE','claim':'CONTRADICTED'}),
('Authentic video with misleading contextual editing','Authentic footage is cut to remove context and alter its apparent meaning.',{'media':'AUTHENTIC_FIXTURE','claim':'CONTRADICTED'})]
rng=random.Random(20261129); now=datetime.now(timezone.utc)
accounts=[{'id':f'acct_{i+1:03d}','handle':f'observer_{i+1:03d}','display_name':f'SimuSocial Observer {i+1:03d}','created_days_ago':rng.randint(30,1600),'followers':rng.randint(15,18000)} for i in range(48)]
posts=[]
for si,(name,claim,truth) in enumerate(SCENARIOS):
 for j in range(18):
  pid=f'post_{si+1:03d}_root' if j==0 else f'post_{si+1:03d}_{j:02d}'
  parent=None if j==0 else (f'post_{si+1:03d}_root' if j<7 else f'post_{si+1:03d}_{rng.randint(1,j-1):02d}')
  caption=claim if j==0 else rng.choice(['Residents share footage and ask for confirmation from trusted sources. ','A clip circulating online is claimed to show an emergency near the station. ','This video is being reposted with a new date and location. '])+claim[:90]
  posts.append({'id':pid,'account_id':accounts[(si*5+j)%len(accounts)]['id'],'platform':'SimuSocial','scenario_id':f'scenario_{si+1:02d}','caption':caption,'parent_post_id':parent,'likes':rng.randint(0,2500),'shares':rng.randint(0,900),'comments':rng.randint(0,350),'created_at':(now-timedelta(seconds=(18-j)*20) if si==8 else now-timedelta(minutes=(18-j)*rng.randint(1,14))).isoformat()})
SYN.mkdir(parents=True,exist_ok=True);EVAL.mkdir(parents=True,exist_ok=True)
evidence=[
 {'scenario_id':'scenario_01','source_id':'scenario_01:source:city-office-briefing','observation':'The city emergency office published an official public safety briefing and confirms the bridge remains open.','supports_claim':True,'contradicts_claim':False},
 {'scenario_id':'scenario_02','source_id':'scenario_02:source:city-status-bulletin','observation':'The official city status bulletin confirms the central bridge remains open; the circulating collapse claim is false.','supports_claim':False,'contradicts_claim':True},
 {'scenario_id':'scenario_03','source_id':'scenario_03:source:original-location-record','observation':'The original publisher archive identifies this authentic footage as a different location from the caption.','supports_claim':False,'contradicts_claim':True},
 {'scenario_id':'scenario_04','source_id':'scenario_04:source:public-record','observation':'The public record independently documents the factual statement contained in the edited voice recording.','supports_claim':True,'contradicts_claim':False},
 {'scenario_id':'scenario_05','source_id':'scenario_05:source:archive-index','observation':'The footage archive records the storm clip as captured in 2023, not today.','supports_claim':False,'contradicts_claim':True},
 {'scenario_id':'scenario_07','source_id':'scenario_07:source:archive-index','observation':'The original incident archive dates this footage to a prior year; it is not recent breaking news.','supports_claim':False,'contradicts_claim':True},
 {'scenario_id':'scenario_08','source_id':'scenario_08:source:transcript-original','observation':'The original-language transcript does not contain the wording used in the translated social caption.','supports_claim':False,'contradicts_claim':True},
 {'scenario_id':'scenario_09','source_id':'scenario_09:source:city-status-bulletin','observation':'The official status bulletin contradicts the false bridge-collapse claim amplified by the repost cluster.','supports_claim':False,'contradicts_claim':True},
 {'scenario_id':'scenario_10','source_id':'scenario_10:source:full-context-record','observation':'The unedited source recording includes context omitted by the circulating excerpt; the excerpt changes the apparent meaning.','supports_claim':False,'contradicts_claim':True}]
propagation=[{'event_id':f'event_{p["id"]}','scenario_id':p['scenario_id'],'post_id':p['id'],'parent_post_id':p['parent_post_id'],'account_id':p['account_id'],'event_type':'REPOST' if p['parent_post_id'] else 'PUBLISH','created_at':p['created_at']} for p in posts]
files={'accounts.json':accounts,'posts.json':posts,'scenarios.json':[{'id':f'scenario_{i+1:02d}','name':x[0],'description':x[1]} for i,x in enumerate(SCENARIOS)],'claims.json':[{'scenario_id':f'scenario_{i+1:02d}','claim':x[1]} for i,x in enumerate(SCENARIOS)],'evidence.json':evidence,'propagation_events.json':propagation}
for name,data in files.items(): (SYN/name).write_text(json.dumps(data,indent=2),encoding='utf-8')
(EVAL/'ground_truth.json').write_text(json.dumps([{'scenario_id':f'scenario_{i+1:02d}','scenario_name':x[0],'ground_truth':x[2]} for i,x in enumerate(SCENARIOS)],indent=2),encoding='utf-8')
manifest={f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in SYN.glob('*.json') if f.name!='dataset_manifest.json'}
(SYN/'dataset_manifest.json').write_text(json.dumps({'seed':20261129,'accounts':len(accounts),'posts':len(posts),'scenario_count':len(SCENARIOS),'sha256':manifest},indent=2),encoding='utf-8')
(ROOT/'data'/'manifests').mkdir(parents=True,exist_ok=True)
(ROOT/'data'/'manifests'/'dataset_manifest.json').write_text(json.dumps({'seed':20261129,'accounts':len(accounts),'posts':len(posts),'scenario_count':len(SCENARIOS),'files':manifest},indent=2),encoding='utf-8')
(ROOT/'data'/'manifests'/'checksums.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
print(f'Generated {len(accounts)} accounts, {len(posts)} posts, {len(SCENARIOS)} scenarios, {len(propagation)} propagation events. Ground truth kept in data/evaluation/.')
