import argparse,json
from .core import load,compare,recommendations,profile

def main():
    p=argparse.ArgumentParser();p.add_argument('file');p.add_argument('--baseline',default='structured');p.add_argument('--candidate',default='bash');p.add_argument('--profiles',action='store_true');a=p.parse_args()
    r=load(a.file); c=compare(r,a.baseline,a.candidate);c['recommendations']=recommendations(c)
    if a.profiles:c['profiles']=[profile(x) for x in r]
    print(json.dumps(c,indent=2))
