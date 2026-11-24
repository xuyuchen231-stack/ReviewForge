"""Lossless response-envelope handling; never repairs scientific content."""
import json,re

def cached_text(record):
 if record.get('finish_reason')=='length':raise ValueError('Cached response is truncated; no automatic reuse')
 text=record.get('text')
 if not isinstance(text,str):raise ValueError('Missing cached response text')
 return text

def parse_json_response(raw):
 text=raw.strip()
 if text.startswith('```'):
  text=re.sub(r'^```(?:json)?\s*','',text);text=re.sub(r'\s*```$','',text)
 try:return json.loads(text),False
 except json.JSONDecodeError:
  # A known syntactic typo, outside JSON string values. Do not guess strings,
  # missing content, numeric values, or bracket completion.
  repaired=re.sub(r'(?m)^(\s*)(id|text|translations|units)"\s*:',r'\1"\2":',text)
  repaired=re.sub(r'(?m)^(\s*"(?:id|text|translations|units)")\s*;',r'\1:',repaired)
  if repaired==text:raise
  return json.loads(repaired),True
