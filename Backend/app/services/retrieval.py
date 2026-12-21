from dataclasses import dataclass
from rapidfuzz import fuzz
@dataclass
class RetrievalHit:
    chunk_id:int; text:str; score:float; metadata:dict
class HybridRetriever:
    def rank_python(self, query:str, chunks:list[dict], vector_scores:dict[int,float]|None=None, limit:int=10)->list[RetrievalHit]:
        vector_scores=vector_scores or {}; hits=[]
        for ch in chunks:
            cid=int(ch.get("id",0)); lex=fuzz.token_set_ratio(query,ch.get("text","") or "")/100
            vec=vector_scores.get(cid,0); score=0.7*lex+0.3*vec
            hits.append(RetrievalHit(cid,ch.get("text",""),score,ch.get("metadata",{})))
        return sorted(hits,key=lambda h:h.score,reverse=True)[:limit]
