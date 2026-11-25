"""Lossless response-envelope handling; never repairs scientific content."""
import json,re

def cached_text(record):
 if record.get('finish_reason')=='length':raise ValueError('Cached response is truncated; no automatic reuse')
 text=record.get('text')
 if not isinstance(text,str):raise ValueError('Missing cached response text')
 return text

def contains_structured_value(text):
 decoder=json.JSONDecoder()
 for match in re.finditer(r'[\[{]',text):
  try:value,_=decoder.raw_decode(text[match.start():])
  except json.JSONDecodeError:continue
  if isinstance(value,(dict,list)):return True
 return False

def parse_json_response(raw):
 text=raw.strip()
 if text.startswith('```'):
  text=re.sub(r'^```(?:json)?\s*','',text);text=re.sub(r'\s*```$','',text)
 try:return json.loads(text),False
 except json.JSONDecodeError:
  fences=list(re.finditer(r'```json\s*(.*?)```',text,re.S))
  if len(fences)>1:raise ValueError('Ambiguous multiple structured responses')
  if fences:
   outside=text[:fences[0].start()]+'\n'+text[fences[0].end():]
   if contains_structured_value(outside):raise ValueError('Ambiguous multiple structured responses')
   text=fences[0].group(1)
  # A known syntactic typo, outside JSON string values. Do not guess strings,
  # missing content, numeric values, or bracket completion.
  repaired=re.sub(r'(?m)^(\s*)(id|text|translations|units)"\s*:',r'\1"\2":',text)
  repaired=re.sub(r'(?m)^(\s*"(?:id|text|translations|units)")\s*;',r'\1:',repaired)
  # Literal TeX in an issue string sometimes contains a JSON-invalid escape.
  # Escape only the invalid backslash, retaining existing valid escape pairs.
  repaired=re.sub(r'(?<!\\)((?:\\\\)*)\\(?!["\\/bfnrtu])',lambda m:m.group(1)+'\\\\',repaired)
  if repaired==text and not fences:raise
  return json.loads(repaired),True
