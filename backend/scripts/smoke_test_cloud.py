"""Synthetic end-to-end checks for the MultiBiz Cloud RAG pipeline."""
import os
import uuid
import fitz
os.environ["VECTOR_COLLECTION"] = "multibiz_chunks_v2_smoke_test"

from fastapi.testclient import TestClient
from app.main import app
from app.rag.engine import retrieve, VECTOR_COLLECTION, GEMINI_MODEL, client as qdrant_client
from app.database.db import get_business, get_document

DATA = {
 "boutique": {"filename":"synthetic_boutique.pdf","headers":["Product ID","Product Name","Sizes","Colors","Fabric","Price","Availability"],"row":["BT-204","Linen Shirt","S, M, L","Ivory, Blue","100% linen","PKR 4,500","In stock"],"policy":"Delivery takes 3-5 business days. Returns are accepted within 14 days if unworn.","cases":[("What sizes, colors, and price are listed for product BT-204?",["BT-204","S, M, L","PKR 4,500"],1),("What is the delivery time and return window?",["3-5 business days","14 days"],2)]},
 "cosmetics": {"filename":"synthetic_cosmetics.pdf","headers":["Product ID","Product Name","Ingredients","Usage","Warning","Price","Variant"],"row":["COS-118","Calm Skin Serum","Niacinamide 5%; aloe vera","Apply two drops nightly","Patch test first","PKR 3,200","30 ml"],"policy":"Store below 25 C and keep away from direct sunlight.","cases":[("What ingredients and usage are listed for COS-118?",["COS-118","Niacinamide 5%","Apply two drops nightly"],1),("What warning and price are shown for Calm Skin Serum?",["Patch test first","PKR 3,200"],1)]},
 "agency": {"filename":"synthetic_agency.pdf","headers":["Service ID","Service Name","Deliverables","Price","Timeline","Conditions"],"row":["AG-12","Starter Website","5-page responsive site","PKR 85,000","10 business days","50% deposit"],"policy":"The client supplies approved copy and brand assets before work begins.","cases":[("What are the price and delivery timeline for service AG-12?",["AG-12","PKR 85,000","10 business days"],1)]},
 "clinic": {"filename":"synthetic_clinic.pdf","headers":["Doctor ID","Doctor Name","Specialty","Timings","Fee","Appointment"],"row":["DR-07","Dr Sara Test","Dermatology","Mon and Wed 16:00-19:00","PKR 2,500","Call 555-0188"],"policy":"Appointment policy: Please call 555-0188 to book. Cancel at least 24 hours before the visit.","cases":[("What are Dr Sara Test's clinic timings and consultation fee?",["DR-07","Mon and Wed 16:00-19:00","PKR 2,500"],1),("How far ahead must appointments be cancelled and how do patients book?",["24 hours","555-0188"],2)]},
}

def make_pdf(headers,row,policy):
 doc=fitz.open(); page=doc.new_page(); x0,y0,total=36,70,540; widths=[total/len(headers)]*len(headers); y=y0
 for values,height in zip((headers,row),(36,58),strict=True):
  x=x0
  for value,width in zip(values,widths,strict=True):
   rect=fitz.Rect(x,y,x+width,y+height); page.draw_rect(rect,color=(0,0,0),width=.7); page.insert_textbox(fitz.Rect(x+2,y+2,x+width-2,y+height-2),str(value),fontsize=7,fontname="helv"); x+=width
  y+=height
 page=doc.new_page(); page.insert_text((50,70),"Business information and policy",fontsize=13); page.insert_textbox(fitz.Rect(50,90,550,180),policy,fontsize=11); data=doc.tobytes(); doc.close(); return data

def profile(category):
 return {"business_name":f"Synthetic {category.title()} Test","description":"Synthetic RAG verification business.","location":"Test City","contact":"555-0100","working_hours":"Weekdays","clothing_types":"Synthetic clothing","stitching":"Both","delivery_returns":"See PDF","payment_methods":"Card","product_types":"Synthetic serum","brands":"Test brand","services":"Synthetic design","skills":"Web design","experience":"Test","delivery_process":"Ten days","client_contact":"555-0100","doctor_name":"Dr Sara Test","specialization":"Dermatology","qualifications":"MD","clinic_address":"Test City","consultation_timings":"Mon and Wed","consultation_fee":"PKR 2,500","appointment_procedure":"Call 555-0188"}

def main():
 llm=bool(os.getenv("GEMINI_API_KEY")); rows=[]; businesses=[]
 with TestClient(app) as api:
  for category,item in DATA.items():
   bid=str(uuid.uuid4()); businesses.append(bid); payload={"business_id":bid,"category_id":category,"profile":profile(category)}
   assert api.post("/business/profile",json=payload).status_code==200
   assert api.get(f"/business/{bid}").json()["category_id"]==category
   payload["profile"]["description"]+=" Profile update verified."; assert api.post("/business/profile",json=payload).status_code==200
   content=make_pdf(item["headers"],item["row"],item["policy"]); uploaded=api.post("/documents/upload",data={"business_id":bid},files={"file":(item["filename"],content,"application/pdf")}); assert uploaded.status_code==200,uploaded.text
   status=api.get(f"/documents/status?business_id={bid}").json(); assert status["status"]=="ready" and status["ready_for_query"] and status["document_id"]==uploaded.json()["document_id"]
   assert get_business(bid) is not None and get_document(bid)["status"]=="ready"
   for query,expected,page in item["cases"]:
    hits=retrieve(bid,query,limit=5); combined="\n".join(h["text"] for h in hits); cited=next((h for h in hits if h.get("page")==page and h.get("source")==item["filename"]),None)
    passed=bool(hits) and all(v.lower() in combined.lower() for v in expected) and all(h["business_id"]==bid for h in hits) and cited is not None
    actual="Retrieved source text verified; Gemini answer not tested."
    if llm:
     result=api.post("/rag/query",json={"business_id":bid,"question":query}); actual=result.json().get("answer",result.text); src=result.json().get("sources",[]) if result.status_code==200 else []
     passed=passed and result.status_code==200 and all(v.lower() in actual.lower() for v in expected) and any(x.get("document")==item["filename"] and x.get("page")==page for x in src)
    rows.append({"category":category,"question":query,"expected":"; ".join(expected),"retrieved":cited["text"] if cited else "No citation","actual":actual,"source":item["filename"] if cited else None,"page":cited.get("page") if cited else None,"pass":passed})
  bad=api.post("/documents/upload",data={"business_id":businesses[0]},files={"file":("broken.pdf",b"%PDF-not-a-real-document","application/pdf")}); status=api.get(f"/documents/status?business_id={businesses[0]}").json(); old=retrieve(businesses[0],DATA["boutique"]["cases"][0][0],limit=5)
  rows.append({"category":"failure recovery","question":"Does a failed replacement keep old data usable?","expected":"error status, previous index still queryable","retrieved":old[0]["text"] if old else "No old result","actual":f"upload={bad.status_code}; status={status['status']}; ready={status['ready_for_query']}","source":None,"page":None,"pass":bad.status_code==422 and status["status"]=="error" and status["ready_for_query"] and bool(old)})
  cross=retrieve(businesses[0],"DR-07 doctor schedule appointment fee",limit=5); rows.append({"category":"business filter","question":"Can boutique retrieve clinic vectors?","expected":"all hits match requested business_id","retrieved":str([h["business_id"] for h in cross]),"actual":"mandatory business filter enforced","source":None,"page":None,"pass":all(h["business_id"]==businesses[0] for h in cross)})
  uq="What is the Antarctic express delivery schedule?"; evidence=retrieve(businesses[0],uq,limit=5)
  if llm:
   response=api.post("/rag/query",json={"business_id":businesses[0],"question":uq}); actual=response.json().get("answer",response.text); abstained=response.status_code==200 and "i couldn't find this information in your uploaded business knowledge" in actual.lower()
  else: actual="Gemini API key missing; abstention not tested."; abstained=False
  rows.append({"category":"unsupported","question":uq,"expected":"configured not-found answer","retrieved":evidence[0]["text"] if evidence else "No results","actual":actual,"source":evidence[0].get("source") if evidence else None,"page":evidence[0].get("page") if evidence else None,"pass":abstained})
  rows.append({"category":"Gemini readiness","question":"Is a Gemini API key configured?","expected":GEMINI_MODEL,"retrieved":"N/A","actual":"configured" if llm else "missing key","source":None,"page":None,"pass":llm})
 cloud=qdrant_client().get_collection(VECTOR_COLLECTION); passed=sum(bool(r["pass"]) for r in rows); cats=[r for r in rows if r["category"] in DATA]
 print(f"Cloud smoke: {sum(1 for r in cats if r['pass'])}/{len(cats)} category retrievals; {passed}/{len(rows)} total checks; points={cloud.points_count}; vector={cloud.config.params.vectors.size}/{cloud.config.params.vectors.distance}")
 for r in rows: print(f"{r['category']} | {'PASS' if r['pass'] else 'FAIL'} | Q: {r['question']} | expected: {r['expected']} | actual: {r['actual'][:140]} | source/page: {r['source']}/{r['page']}")
 print("Synthetic test rows and vectors remain in Cloud; existing proposal and local Qdrant were not used.")
 if passed!=len(rows): raise SystemExit(1)

if __name__=="__main__": main()