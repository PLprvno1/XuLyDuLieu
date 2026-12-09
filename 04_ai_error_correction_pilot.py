#!/usr/bin/env python3
"""Tool 04: reproducible, non-destructive Vietnamese error-correction pilot."""
import argparse, csv, hashlib, json, random, re, sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

MODEL_ID = 'yammdd/vietnamese-error-correction'
NEG = re.compile(r'(?i)(?<!\w)(?:không|ko|k|chẳng|chả|chưa|đừng|hết|tệ|dở|thất vọng|quá tệ)(?!\w)')
BRAND = re.compile(r'(?i)highlands?|hcm|coffee|cà phê|starbucks|phúc long')
URL = re.compile(r'https?://\S+|www\.\S+|\S+@\S+|@[\w.]+|#[\w]+')
SENTIMENT = re.compile(r'(?i)(?<!\w)(?:ngon|dở|tệ|tốt|xấu|thích|ghét|vui|buồn|chán|thất vọng|tuyệt|ổn|đắt|rẻ|chậm|nhanh|thô lỗ|nhiệt tình)(?!\w)')
FIELDS = ['review_id','place_id','qa_row_number','raw_comment','clean_comment_basic','clean_comment_teencode','ai_input','ai_suggestion','ai_status','ai_changed','risk_flags','review_meaning_preserved','review_polarity_preserved','review_decision','review_note']

def sha(s): return hashlib.sha256(s.encode('utf-8')).hexdigest()
def load(path):
    with path.open('r',encoding='utf-8-sig',newline='') as f:
        rd=csv.DictReader(f)
        if not {'clean_comment_basic','clean_comment_teencode','review_id','place_id'} <= set(rd.fieldnames or []):
            raise ValueError('CSV thiếu cột bắt buộc: clean_comment_basic, clean_comment_teencode, review_id, place_id')
        return list(rd)
def risk(before,after):
    flags=[]
    for name,pat in [('negation',NEG),('brand_or_place',BRAND),('sentiment_word',SENTIMENT),('url_mention_hashtag',URL)]:
        if sorted(x.casefold() for x in pat.findall(before)) != sorted(x.casefold() for x in pat.findall(after)):
            flags.append(name)
    if len(after.strip()) == 0: flags.append('empty_output')
    if len(after) > max(50,len(before)*1.8) or len(after) < len(before)*0.45: flags.append('length_shift')
    return ';'.join(flags)
def select(rows,n,seed):
    valid=[r for r in rows if (r.get('clean_comment_teencode') or '').strip()]
    changed=[r for r in valid if r.get('clean_comment_basic','') != r.get('clean_comment_teencode','')]
    unchanged=[r for r in valid if r.get('clean_comment_basic','') == r.get('clean_comment_teencode','')]
    rng=random.Random(seed)
    rng.shuffle(changed); rng.shuffle(unchanged)
    # Balanced representation of teencode-changed and unchanged reviews.
    first=min(len(changed),(n+1)//2)
    second=min(len(unchanged),n-first)
    chosen=changed[:first]+unchanged[:second]
    if len(chosen)<n:
        chosen+=changed[first:first+n-len(chosen)]
    if len(chosen)<n:
        chosen+=unchanged[second:second+n-len(chosen)]
    rng.shuffle(chosen)
    return chosen

def main():
    ap=argparse.ArgumentParser(description='Tool 04 - Vietnamese error correction pilot')
    ap.add_argument('--input',default=r'F:\XuLy\03_teencode\clean_teencode.csv')
    ap.add_argument('--output',default=r'F:\XuLy\04_ai_pilot')
    ap.add_argument('--sample-size',type=int,default=120)
    ap.add_argument('--seed',type=int,default=20261116)
    ap.add_argument('--mode',choices=['prepare','infer'],default='prepare',help='prepare: no model download; infer: run model')
    ap.add_argument('--max-input-tokens',type=int,default=256)
    ap.add_argument('--max-new-tokens',type=int,default=256)
    args=ap.parse_args()
    if args.sample_size<1: ap.error('--sample-size must be positive')
    source=Path(args.input); out=Path(args.output);out.mkdir(parents=True,exist_ok=True)
    rows=load(source)
    if not rows: raise ValueError('CSV rỗng')
    picked=select(rows,args.sample_size,args.seed)
    if not picked: raise ValueError('Không có bình luận hợp lệ')
    model=None; tokenizer=None; device='cpu'
    if args.mode=='infer':
        try:
            import torch
            from transformers import AutoTokenizer, AutoModelForSeq2SeqLM
        except ImportError as e:
            raise RuntimeError('Cần cài torch, transformers, sentencepiece, safetensors: py -m pip install torch transformers sentencepiece safetensors') from e
        print('[MODEL] Loading',MODEL_ID,flush=True)
        tokenizer=AutoTokenizer.from_pretrained(MODEL_ID)
        model=AutoModelForSeq2SeqLM.from_pretrained(MODEL_ID)
        device='cuda' if torch.cuda.is_available() else 'cpu'
        model.to(device).eval()
    output=[]; counts=Counter()
    for idx,r in enumerate(picked,1):
        before=r.get('clean_comment_teencode','')
        suggestion='';status='not_run';flags=''
        if model is not None:
            try:
                import torch
                encoded=tokenizer(before,return_tensors='pt',truncation=False)
                if encoded['input_ids'].shape[1] > args.max_input_tokens:
                    status='skipped_long_input'
                else:
                    encoded={k:v.to(device) for k,v in encoded.items()}
                    with torch.inference_mode():
                        generated=model.generate(**encoded,max_new_tokens=args.max_new_tokens,num_beams=1,do_sample=False)
                    suggestion=tokenizer.decode(generated[0],skip_special_tokens=True).strip()
                    status='ok'
                    flags=risk(before,suggestion)
            except Exception as exc:
                status='error:'+type(exc).__name__
        record={k:'' for k in FIELDS}
        for k in ('review_id','place_id','qa_row_number','raw_comment','clean_comment_basic','clean_comment_teencode'):
            record[k]=r.get(k,'')
        record.update(ai_input=before,ai_suggestion=suggestion,ai_status=status,ai_changed=str(status=='ok' and before!=suggestion),risk_flags=flags)
        output.append(record);counts[status]+=1
        if model is not None and (idx%10==0 or idx==len(picked)):
            print(f'[INFER] {idx}/{len(picked)}',flush=True)
    target=out/'ai_pilot_review.csv'
    with target.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=FIELDS);w.writeheader();w.writerows(output)
    meta={'tool':'04_ai_error_correction_pilot','mode':args.mode,'model':MODEL_ID,'source':str(source),'source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'sample_size_requested':args.sample_size,'sample_size_actual':len(output),'seed':args.seed,'device':device,'status_counts':dict(counts),'teencode_changed_in_sample':sum(r['clean_comment_basic']!=r['clean_comment_teencode'] for r in output),'ai_changed':sum(r['ai_changed']=='True' for r in output),'risk_flagged':sum(bool(r['risk_flags']) for r in output),'created_at_utc':datetime.now(timezone.utc).isoformat(),'notes':['AI suggestion is not an approved correction','Never use review_decision without manual review','Sample is for qualitative assessment, not a population estimate','Long inputs are skipped, not truncated']}
    (out/'ai_pilot_report.json').write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding='utf-8')
    md=f'''# TOOL 04 — AI Error Correction Pilot\n\n- Mode: `{args.mode}`\n- Model: `{MODEL_ID}`\n- Input: `{source}`\n- SHA256: `{meta['source_sha256']}`\n- Rows input: **{len(rows)}**\n- Pilot rows: **{len(output)}** (seed {args.seed})\n- Teencode changed in sample: **{meta['teencode_changed_in_sample']}**\n- AI changed: **{meta['ai_changed']}**\n- Risk flagged: **{meta['risk_flagged']}**\n- Status counts: `{dict(counts)}`\n\n## Important\n\nAI output is a **suggestion only**. Review `ai_pilot_review.csv` and fill `review_meaning_preserved`, `review_polarity_preserved`, `review_decision`, `review_note` manually. Do not overwrite raw/basic/teencode columns. No claim of accuracy or sentiment preservation without manual labels.\n'''
    (out/'ai_pilot_report.md').write_text(md,encoding='utf-8')
    print(f'[TOOL 04] mode={args.mode} input={len(rows)} pilot={len(output)} output={out}')
    print('[FILES]',target,'|',out/'ai_pilot_report.md')

if __name__=='__main__':
    try:main()
    except Exception as exc:
        print('[ERROR]',exc,file=sys.stderr);sys.exit(1)
