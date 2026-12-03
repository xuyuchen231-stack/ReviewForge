"""Exact paragraph-bounded deltas; does not grant admission or review budgets."""
import difflib
import re


def paragraph_deltas(before,after):
    """Return unique complete old-paragraph anchors and exact replacements.

    The caller still binds every changed claim to evidence and submits a real
    revision scope. Unchanged equations/paragraphs remain outside the targets.
    """
    if before==after:return []
    if not before:raise ValueError('A nonempty accepted parent region is required')
    opcodes=difflib.SequenceMatcher(None,before,after,autojunk=False).get_opcodes()
    breaks=[0]+[m.end() for m in re.finditer(r'\n[ \t]*\n',before)]+[len(before)]
    breaks=sorted(set(breaks));blocks=list(zip(breaks,breaks[1:]));regions=[]
    for tag,a,b,_,_ in opcodes:
        if tag=='equal':continue
        touched=[(s,e) for s,e in blocks if (s<b and e>a) or (a==b and s<=a<e)]
        if not touched:touched=[blocks[-1]]
        start,end=touched[0][0],touched[-1][1]
        while before.count(before[start:end])!=1:
            preceding=[s for s,e in blocks if e<=start]
            following=[e for s,e in blocks if s>=end]
            if following:end=following[0]
            elif preceding:start=preceding[-1]
            else:raise ValueError('Could not bind a unique parent paragraph')
        regions.append((start,end))
    merged=[]
    for start,end in sorted(regions):
        if merged and start<merged[-1][1]:merged[-1]=(merged[-1][0],max(end,merged[-1][1]))
        elif not merged or (start,end)!=merged[-1]:merged.append((start,end))
    def mapped(position,edge):
        candidates=[]
        for tag,a,b,c,d in opcodes:
            if tag=='equal' and a<=position<=b:candidates.append(c+position-a)
            elif a==b==position:candidates.extend([c,d])
            elif a<=position<=b:
                if position==a:candidates.append(c)
                elif position==b:candidates.append(d)
                else:candidates.append(c if edge=='start' else d)
        return (min(candidates) if edge=='start' else max(candidates)) if candidates else (0 if position==0 else len(after))
    # A character matcher can align repeated words across a paragraph boundary.
    # Merge such neighboring regions rather than duplicating an insertion or
    # silently dropping a sentence. The unchanged gap must remain byte-exact.
    while True:
        changed=False
        for index in range(len(merged)-1):
            a,b=merged[index];c,d=merged[index+1]
            left,right=mapped(b,'end'),mapped(c,'start')
            if left>right or before[b:c]!=after[left:right]:
                merged[index:index+2]=[(a,d)];changed=True;break
        if changed:continue
        first,last=merged[0],merged[-1]
        if before[:first[0]]!=after[:mapped(first[0],'start')]:
            merged[0]=(0,first[1]);continue
        if before[last[1]:]!=after[mapped(last[1],'end'):]:
            merged[-1]=(last[0],len(before));continue
        break
    rows=[]
    for start,end in merged:
        old=before[start:end];new=after[mapped(start,'start'):mapped(end,'end')]
        if old!=new:rows.append({'start':start,'end':end,'before':old,'after':new})
    assembled=before
    for row in reversed(rows):assembled=assembled[:row['start']]+row['after']+assembled[row['end']:]
    if assembled!=after:
        raise ValueError('Paragraph delta mapping is ambiguous; preserve source and provide explicit anchors')
    return rows
