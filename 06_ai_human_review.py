#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tool 06: offline human review of AI text corrections (no automatic approvals)."""
import argparse, csv, difflib, hashlib, json, os, tempfile, datetime
from pathlib import Path

DEFAULT_INPUT = Path(r'F:\XuLy\05_ai_audit\ai_audit_review.csv')
DEFAULT_OUTPUT = Path(r'F:\XuLy\06_human_review')
FIELDS = ['review_meaning_preserved','review_polarity_preserved','review_decision','review_note']
ALLOWED = {'review_meaning_preserved': {'','yes','no','uncertain'}, 'review_polarity_preserved': {'','yes','no','uncertain'}, 'review_decision': {'','approve','reject','hold'}}
REQUIRED = {'review_id','ai_input','ai_suggestion','ai_changed','ai_status','audit_priority'}

def read_csv(path):
    with path.open('r', encoding='utf-8-sig', newline='') as f:
        reader=csv.DictReader(f)
        if not reader.fieldnames or not REQUIRED.issubset(reader.fieldnames):
            raise ValueError('CSV thiếu cột: '+', '.join(sorted(REQUIRED-set(reader.fieldnames or []))))
        rows=list(reader)
        if not rows: raise ValueError('CSV không có dữ liệu')
        for i,r in enumerate(rows,2):
            for k,values in ALLOWED.items():
                if r.get(k,'').strip().lower() not in values:
                    raise ValueError(f'Dòng {i}: giá trị không hợp lệ ở {k}: {r.get(k)}')
        return list(reader.fieldnames), rows

def row_key(r):
    return (r.get('review_id',''),r.get('place_id',''),r.get('qa_row_number',''))

def changed(r): return str(r.get('ai_changed','')).strip().lower() in ('true','1','yes') and r.get('ai_status','').lower()=='ok'

def validate(r):
    a=r.get('review_meaning_preserved','').strip().lower(); b=r.get('review_polarity_preserved','').strip().lower(); d=r.get('review_decision','').strip().lower()
    if d=='approve' and (a!='yes' or b!='yes' or not changed(r)):
        return 'Chỉ approve khi AI đã thay đổi và cả nghĩa/cảm xúc đều yes.'
    if d=='reject' and not changed(r): return 'Không thể reject mẫu AI không thay đổi.'
    if d in ('approve','reject') and (a=='' or b==''): return 'Hãy đánh giá cả nghĩa và cảm xúc.'
    return ''

def atomic_csv(path, headers, rows):
    path.parent.mkdir(parents=True,exist_ok=True)
    fd,temp=tempfile.mkstemp(prefix='.tmp_review_',suffix='.csv',dir=str(path.parent))
    try:
        with os.fdopen(fd,'w',encoding='utf-8-sig',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=headers,extrasaction='ignore');writer.writeheader();writer.writerows(rows);f.flush();os.fsync(f.fileno())
        os.replace(temp,path)
    finally:
        if os.path.exists(temp):os.unlink(temp)

def stats(rows):
    from collections import Counter
    eligible=[r for r in rows if changed(r)]
    d=Counter(r.get('review_decision','').strip().lower() or 'unreviewed' for r in eligible)
    return {'total':len(rows),'ai_changed':len(eligible),'not_changed_or_not_processed':len(rows)-len(eligible), 'reviewed_changed':sum(d[x] for x in ('approve','reject','hold')),'decisions_changed':dict(d), 'approval_rate_among_approved_or_rejected':round(d['approve']/(d['approve']+d['reject']),4) if d['approve']+d['reject'] else None, 'note':'This is not a population accuracy estimate; pilot sampling and manual decisions require methodological reporting.'}

def export_report(out,source,rows):
    s=stats(rows);s['source']=str(source);s['updated_utc']=datetime.datetime.now(datetime.timezone.utc).isoformat()
    (out/'human_review_report.json').write_text(json.dumps(s,ensure_ascii=False,indent=2),encoding='utf-8')
    (out/'human_review_report.md').write_text('# TOOL 06 — HUMAN REVIEW\n\n'+'\n'.join(f'- **{k}**: {v}' for k,v in s.items())+'\n\nKhông dùng tỷ lệ duyệt để khẳng định độ chính xác đại diện của AI.\n',encoding='utf-8')

def main():
    p=argparse.ArgumentParser(description='Offline review of AI correction suggestions')
    p.add_argument('--input',type=Path,default=DEFAULT_INPUT);p.add_argument('--outdir',type=Path,default=DEFAULT_OUTPUT)
    p.add_argument('--summary-only',action='store_true',help='No GUI; create reports from existing review CSV')
    args=p.parse_args();source=args.input;out=args.outdir;dest=out/'ai_human_review.csv'
    if not source.is_file():p.error(f'Không tìm thấy input: {source}')
    headers,rows=read_csv(source)
    for f in FIELDS:
        if f not in headers:headers.append(f)
    if dest.exists():
        _,previous=read_csv(dest)
        by_key={row_key(r):r for r in previous}
        if len(by_key)!=len(previous):p.error('File kết quả cũ có khóa dòng trùng; cần xử lý trước.')
        # Preserve reviewed fields only, refuse silent transfer to altered AI suggestions.
        for r in rows:
            old=by_key.get(row_key(r))
            if old and old.get('ai_input')==r.get('ai_input') and old.get('ai_suggestion')==r.get('ai_suggestion'):
                for f in FIELDS:r[f]=old.get(f,'')
            elif old and any(old.get(f,'') for f in FIELDS):
                p.error('Input AI thay đổi so với bản đã duyệt. Hãy dùng --outdir khác để tránh mất quyết định.')
    for i,r in enumerate(rows,2):
        error=validate(r)
        if error:p.error(f'Dòng {i}: {error}')
    if args.summary_only:
        atomic_csv(dest,headers,rows);export_report(out,source,rows)
        print('[TOOL 06]',stats(rows));print('OUTPUT:',dest);return
    try:
        import tkinter as tk
        from tkinter import ttk,messagebox
    except ImportError:
        p.error('Python không có tkinter; dùng bản Python Windows tiêu chuẩn hoặc --summary-only')
    root=tk.Tk();root.title('Tool 06 | Kiểm duyệt sửa lỗi AI - Highlands Coffee');root.geometry('1140x800');root.minsize(820,650)
    current=[0];indexes=[i for i,r in enumerate(rows) if changed(r)]
    if not indexes: print('Không có mẫu AI thay đổi.');atomic_csv(dest,headers,rows);export_report(out,source,rows);return
    def first_priority(i):
        r=rows[i]; return ({'high':0,'medium':1,'low':2}.get(r.get('audit_priority','').lower(),3),i)
    indexes.sort(key=first_priority)
    mode=tk.StringVar(value='Tất cả mẫu AI thay đổi')
    title=tk.StringVar();priority=tk.StringVar();meaning=tk.StringVar();polarity=tk.StringVar();decision=tk.StringVar();note=tk.StringVar()
    top=ttk.Frame(root,padding=12);top.pack(fill='x')
    ttk.Label(top,text='Tool 06 — Kiểm duyệt thay đổi AI',font=('Segoe UI',17,'bold')).pack(anchor='w')
    ttk.Label(top,text='Đọc nguyên văn → so sánh → đánh giá nghĩa và cảm xúc → chọn quyết định. Không tự duyệt.',wraplength=1000).pack(anchor='w',pady=4)
    bar=ttk.Frame(root,padding=(12,0));bar.pack(fill='x')
    ttk.Label(bar,textvariable=title,font=('Segoe UI',11,'bold')).pack(side='left')
    ttk.Label(bar,textvariable=priority).pack(side='right')
    frame=ttk.Frame(root,padding=12);frame.pack(fill='both',expand=True)
    def textpanel(parent,label):
        ttk.Label(parent,text=label,font=('Segoe UI',10,'bold')).pack(anchor='w')
        t=tk.Text(parent,height=5,wrap='word',font=('Segoe UI',11),undo=False)
        t.pack(fill='both',expand=True,pady=(3,10));t.configure(state='disabled');return t
    raw=textpanel(frame,'Bản gốc (raw_comment)')
    teencode=textpanel(frame,'Sau chuẩn hóa Teencode')
    ai=textpanel(frame,'Đề xuất AI (đánh dấu thay đổi so với ai_input)')
    ai.tag_configure('add',background='#d7f5df',foreground='#14532d')
    flags=tk.StringVar();ttk.Label(frame,textvariable=flags,wraplength=1030,foreground='#9a3412').pack(anchor='w',pady=5)
    choices=ttk.Frame(root,padding=(12,2));choices.pack(fill='x')
    for label,var,vals in [('Giữ nguyên ý nghĩa?',meaning,['','yes','no','uncertain']),('Giữ nguyên cảm xúc?',polarity,['','yes','no','uncertain']),('Quyết định',decision,['','approve','reject','hold'])]:
        section=ttk.Frame(choices);section.pack(side='left',padx=(0,24));ttk.Label(section,text=label).pack(anchor='w')
        ttk.Combobox(section,textvariable=var,values=vals,width=15,state='readonly').pack()
    note_frame=ttk.Frame(root,padding=(12,8));note_frame.pack(fill='x')
    ttk.Label(note_frame,text='Ghi chú (lý do, nhất là khi reject/hold)').pack(anchor='w')
    ttk.Entry(note_frame,textvariable=note).pack(fill='x')
    bottom=ttk.Frame(root,padding=12);bottom.pack(fill='x')
    progress=tk.StringVar();ttk.Label(bottom,textvariable=progress).pack(side='right')
    def set_text(t,value):
        t.configure(state='normal');t.delete('1.0','end');t.insert('1.0',value or '');t.configure(state='disabled')
    def paint_ai(t,old,new):
        t.configure(state='normal');t.delete('1.0','end')
        a=old.split();b=new.split();seq=difflib.SequenceMatcher(None,a,b,autojunk=False)
        for op,_,_,j1,j2 in seq.get_opcodes():
            chunk=' '.join(b[j1:j2]);
            if not chunk:continue
            if t.index('end-1c')!='1.0':t.insert('end',' ')
            t.insert('end',chunk,('add',) if op!='equal' else ())
        t.configure(state='disabled')
    def show():
        i=indexes[current[0]];r=rows[i]
        title.set(f'Mẫu {current[0]+1}/{len(indexes)} | Dòng nguồn {r.get("qa_row_number",i+2)}')
        priority.set('Mức cảnh báo: '+r.get('audit_priority','').upper())
        set_text(raw,r.get('raw_comment',''));set_text(teencode,r.get('clean_comment_teencode',''))
        paint_ai(ai,r.get('ai_input',''),r.get('ai_suggestion',''))
        flags.set('Cờ cảnh báo: '+(r.get('audit_flags','') or r.get('risk_flags','') or 'Không có')+'  |  '+r.get('word_changes_preview',''))
        meaning.set(r.get('review_meaning_preserved',''));polarity.set(r.get('review_polarity_preserved',''))
        decision.set(r.get('review_decision',''));note.set(r.get('review_note',''))
        s=stats(rows);progress.set(f'Đã quyết định {s["reviewed_changed"]}/{s["ai_changed"]} mẫu thay đổi')
    def save():
        r=rows[indexes[current[0]]]
        values={'review_meaning_preserved':meaning.get(),'review_polarity_preserved':polarity.get(),'review_decision':decision.get(),'review_note':note.get()}
        candidate=dict(r,**values);error=validate(candidate)
        if error:messagebox.showwarning('Quyết định chưa hợp lệ',error);return False
        r.update(values)
        try:
            atomic_csv(dest,headers,rows);export_report(out,source,rows)
        except Exception as e:messagebox.showerror('Không lưu được',str(e));return False
        return True
    def move(delta):
        if save():current[0]=(current[0]+delta)%len(indexes);show()
    def jump_unreviewed():
        if not save():return
        for j in list(range(current[0]+1,len(indexes)))+list(range(0,current[0]+1)):
            if not rows[indexes[j]].get('review_decision','').strip():current[0]=j;show();return
        messagebox.showinfo('Hoàn thành','Tất cả mẫu AI thay đổi đã có quyết định (approve/reject/hold).')
    ttk.Button(bottom,text='← Trước',command=lambda:move(-1)).pack(side='left',padx=3)
    ttk.Button(bottom,text='Lưu',command=lambda: (save() and show())).pack(side='left',padx=3)
    ttk.Button(bottom,text='Tiếp →',command=lambda:move(1)).pack(side='left',padx=3)
    ttk.Button(bottom,text='Mẫu chưa duyệt tiếp theo',command=jump_unreviewed).pack(side='left',padx=3)
    def closing():
        if save():root.destroy()
    root.protocol('WM_DELETE_WINDOW',closing)
    show();root.mainloop()
    print('[TOOL 06] OUTPUT:',dest)

if __name__=='__main__':main()
