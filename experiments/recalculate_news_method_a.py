"""Incremental accounting repair; never extracts news or reruns frozen Price strategy."""
import sys,argparse,logging
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from method.news_method_a import recalculate
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--original',default='result/news_only/run_1794547316521639000');p.add_argument('--output',required=True);a=p.parse_args()
    logging.basicConfig(level=logging.INFO,format='%(asctime)s %(message)s')
    recalculate(a.original,a.output)
