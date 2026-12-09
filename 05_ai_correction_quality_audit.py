#!/usr/bin/env python3
"""Tool 05: conservative, reproducible quality audit for Tool 04 suggestions.
No model inference, no automatic approval, no modification to input files.
"""
import argparse,csv,json,re,hashlib,collections,datetime,unicodedata
from pathlib import Path
from difflib import SequenceMatcher

FIELDS=['review_id','place_id','qa_row_number','raw_comment','clean_comment_basic','clean_comment_teencode','ai_input','ai_suggestion','ai_status','ai_changed','risk_flags','audit_priority','audit_flags','word_changes_preview','review_meaning_preserved','review_polarity_preserved','review_decision','review_note']
REVIEW=['review_meaning_preserved','review_polarity_preserved','review_decision','review_note']
NEG=re.compile(r'(?iu)\b(không|chẳng|chả|chưa|đừng|khỏi|ko|k|hok|hông|khôg|chớ|đâu|chả)\b')
BRAND=re.compile(r'(?iu)\b(highlands?|hlands?|phindi|freeze|trà sen vàng|hcm|sài gòn)\b')
ABBR=re.compile(r'(?iu)\b(nv|hl|hlands|dth|cf|vs|k|ko|dc|đc|nch|bth|nđc)\b')
PRICE=re.compile(r'(?iu)(?<!\w)\d+(?:[.,]\d+)?\s*(?:k|đ|vnd|₫|nghìn|triệu|ml|l)(?!\w)')
EXPRESS=re.compile(r'(?iu)([a-zà-ỹ])\1{2,}')
EMOJI=re.compile(r'[\U0001F300-\U0001FAFF\u2764\ufe0f]')
SENTIMENT=re.compile(r'(?iu)\b(ngon|dở|tệ|tốt|kém|thích|ghét|tuyệt|thất vọng|hài lòng|vui|buồn|đắt|rẻ|ổn|chán|dễ thương|thân thiện|ồn|bẩn|sạch|nóng|lạnh)\b')

def read_csv(path):
    with path.open('r',encoding='utf-8-sig',newline='') as f:
        r=csv.DictReader(f)
        if not r.fieldnames: raise ValueError('CSV thiếu header')
        needed={'review_id','ai_input','ai_suggestion','ai_status','ai_changed'}
        if not needed.issubset(r.fieldnames):raise ValueError('CSV thiếu cột: '+', '.join(sorted(needed-set(r.fieldnames))))
        return list(r)

def norm(s):return unicodedata.normalize('NFC',s or '').strip()
def tokens(s):return re.findall(r'\w+|[^\w\s]',norm(s),re.UNICODE)
def key(row):return (row.get('review_id',''),row.get('place_id',''),row.get('qa_row_number',''))
def sha(s):return hashlib.sha256(s.encode('utf-8')).hexdigest()
def changed(s):return str(s).strip().lower() in ('true','1','yes')
def changes(a,b):
    x,y=tokens(a),tokens(b)
    dif=[]
    for tag,i,j,k,l in SequenceMatcher(None,x,y,autojunk=False).get_opcodes():
        if tag!='equal':dif.append((tag,' '.join(x[i:j]),' '.join(y[k:l])))
    return dif

def assess(row):
    a,b=norm(row.get('ai_input','')),norm(row.get('ai_suggestion',''))
    status=row.get('ai_status','').strip()
    if status!='ok':return ('not_processed',['ai_not_processed'],[])
    if a==b:return ('unchanged',[],[])
    flags=[]; dif=changes(a,b)
    def flag(name):
        if name not in flags:flags.append(name)
    if NEG.findall(a)!=NEG.findall(b):flag('negation_changed')
    if BRAND.findall(a)!=BRAND.findall(b):flag('brand_or_product_changed')
    if ABBR.findall(a)!=ABBR.findall(b):flag('ambiguous_abbreviation_changed')
    if PRICE.findall(a)!=PRICE.findall(b):flag('price_or_quantity_changed')
    if EXPRESS.findall(a)!=EXPRESS.findall(b):flag('emphasis_changed')
    if EMOJI.findall(a)!=EMOJI.findall(b):flag('emoji_changed')
    if SENTIMENT.findall(a)!=SENTIMENT.findall(b):flag('sentiment_vocabulary_changed')
    if len(b)<len(a)*.70 or len(b)>len(a)*1.4:flag('large_length_change')
    if len(dif)>8:flag('many_edits')
    if row.get('risk_flags','').strip():flag('tool04_risk_flag')
    if any(f in flags for f in ('negation_changed','brand_or_product_changed','price_or_quantity_changed','sentiment_vocabulary_changed','large_length_change')):p='high'
    elif flags:p='medium'
    else:p='low'
    return p,flags,dif

def main():
    ap=argparse.ArgumentParser(description='Tool 05 - audit of Tool 04 AI correction pilot')
    ap.add_argument('--input',default=r'F:\XuLy\04_ai_pilot\ai_pilot_review.csv')
    ap.add_argument('--outdir',default=r'F:\XuLy\05_ai_audit')
    ap.add_argument('--review-file',help='Optional previously edited audit_review.csv, to preserve manual decisions')
    a=ap.parse_args();src=Path(a.input);out=Path(a.outdir);out.mkdir(parents=True,exist_ok=True)
    rows=read_csv(src)
    existing={}
    if a.review_file:
        old=Path(a.review_file)
        with old.open(encoding='utf-8-sig',newline='') as f:
            for r in csv.DictReader(f):
                k=key(r)
                if k in existing:raise ValueError('Trùng khóa trong review-file: '+str(k))
                existing[k]=r
    seen=set(); result=[]; counter=collections.Counter();flag_counts=collections.Counter();review_counts=collections.Counter();conflicts=[]
    for r in rows:
        k=key(r)
        if k in seen:raise ValueError('Trùng khóa trong input: '+str(k))
        seen.add(k)
        priority,flags,dif=assess(r)
        counter[priority]+=1
        for f in flags:flag_counts[f]+=1
        rec={c:r.get(c,'') for c in FIELDS}
        rec['audit_priority']=priority;rec['audit_flags']=';'.join(flags)
        rec['word_changes_preview']=' | '.join(f'{t}: {x[:90]} => {y[:90]}' for t,x,y in dif[:8])
        old=existing.get(k)
        if old:
            if norm(old.get('ai_input',''))!=norm(r.get('ai_input','')) or norm(old.get('ai_suggestion',''))!=norm(r.get('ai_suggestion','')):
                conflicts.append(k);continue
            for c in REVIEW:rec[c]=old.get(c,'')
        result.append(rec)
        decision=norm(rec['review_decision']).lower()
        if decision and decision not in ('approve','reject','hold'):
            raise ValueError('review_decision không hợp lệ: '+decision)
        review_counts[decision or 'unreviewed']+=1
    if conflicts:raise ValueError(f'{len(conflicts)} dòng review-file có văn bản AI khác input; từ chối ghép để bảo vệ nhãn. Ví dụ: {conflicts[:2]}')
    # Do not overwrite an already edited output by accident
    output=out/'ai_audit_review.csv'
    if output.exists() and not a.review_file:raise FileExistsError(f'{output} đã tồn tại. Dùng --review-file để bảo toàn quyết định hoặc chọn --outdir mới.')
    with output.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=FIELDS,extrasaction='ignore');w.writeheader();w.writerows(result)
    processed=sum(counter[x] for x in ('high','medium','low'))
    changed_count=sum(1 for r in result if norm(r['ai_status'])=='ok' and norm(r['ai_input'])!=norm(r['ai_suggestion']))
    reviewed=[r for r in result if norm(r['review_decision']).lower() in ('approve','reject')]
    summary={'tool':'05_ai_correction_quality_audit','source':str(src),'source_sha256':hashlib.sha256(src.read_bytes()).hexdigest(),'total_rows':len(rows),'status_by_priority':dict(counter),'ai_changed':changed_count,'review_decisions':dict(review_counts),'flag_counts':dict(flag_counts),'manual_decisions_approve_reject':len(reviewed),'notes':['Audit flags are heuristics, not ground truth','No AI suggestion automatically approved','Do not estimate accuracy from nonrandom manually reviewed subset','AI output is not sentiment labels']}
    (out/'ai_audit_report.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    md=['# TOOL 05 — AI Correction Quality Audit','',f'- Đầu vào: `{src}`',f'- Tổng mẫu: **{len(rows)}**',f'- AI có thay đổi: **{changed_count}**',f'- Cảnh báo ưu tiên cao: **{counter["high"]}**; trung bình: **{counter["medium"]}**; thấp: **{counter["low"]}**; không xử lý/không đổi: **{counter["not_processed"]+counter["unchanged"]}**','', '## Thống kê cờ rủi ro','']
    md += [f'- `{k}`: {v}' for k,v in flag_counts.most_common()]
    md += ['', '## Hướng dẫn duyệt','', '1. Mở `ai_audit_review.csv`, ưu tiên các dòng `high`, sau đó `medium`, `low`.','2. Điền `review_meaning_preserved` và `review_polarity_preserved` bằng `yes`/`no`/`uncertain`.','3. Điền `review_decision` bằng `approve`/`reject`/`hold`; thêm lý do vào `review_note`.','4. Chỉ `approve` khi bảo toàn cả nghĩa lẫn sắc thái cảm xúc; không được coi cờ rủi ro là nhãn thật.','5. Nếu chạy lại, dùng `--review-file` trỏ tới file đã duyệt và `--outdir` mới, để giữ nguyên đánh giá.','6. Các tỷ lệ trên tập con do người chọn duyệt không phải độ chính xác đại diện cho toàn bộ dữ liệu.','', '**Không tự động áp dụng sửa lỗi AI vào 21.605 bình luận.**']
    (out/'ai_audit_report.md').write_text('\n'.join(md)+'\n',encoding='utf-8')
    print(f'[TOOL 05] rows={len(rows)} changed={changed_count} high={counter["high"]} medium={counter["medium"]} low={counter["low"]} unprocessed={counter["not_processed"]}')
    print('[OUTPUT]',out)
if __name__=='__main__':main()
