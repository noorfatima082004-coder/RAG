import { useEffect, useMemo, useState } from 'react'
import { ArrowLeft, ArrowRight, Check, CheckCircle2, ChevronRight, CircleHelp, Clock3, CloudUpload, FileSpreadsheet, FileText, HeartPulse, Layers3, LoaderCircle, MessageCircle, Paperclip, Send, ShieldCheck, Sparkles, Store, WandSparkles, X } from 'lucide-react'
import { api } from './services/api'

const storedId = () => localStorage.getItem('multibiz.businessId') || ''
const prettySize = (bytes) => bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`
const STEPS = ['Business', 'Knowledge', 'Assistant']

export default function App() {
  const [category, setCategory] = useState(null)
  const [categories, setCategories] = useState([])
  const [form, setForm] = useState(null)
  const [answers, setAnswers] = useState({})
  const [business, setBusiness] = useState(null)
  const [document, setDocument] = useState(null)
  const [file, setFile] = useState(null)
  const [step, setStep] = useState(0)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [dragging, setDragging] = useState(false)
  const [question, setQuestion] = useState('')
  const [messages, setMessages] = useState([])
  const [busy, setBusy] = useState(false)
  const [ready, setReady] = useState(false)

  useEffect(() => { api.categories().then(setCategories).catch((e) => setError(`API unavailable: ${e.message}`)) }, [])
  useEffect(() => {
    const id = storedId()
    if (!id) return
    Promise.all([api.business(id), api.status(id)]).then(([profile, status]) => {
      setBusiness(profile)
      setCategory({ id: profile.category_id, name: profile.category_id })
      setDocument(status.status === 'not_uploaded' ? null : status)
      const isReady = Boolean(status.ready_for_query)
      setReady(isReady)
      setStep(isReady ? 2 : 1)
    }).catch((e) => setError(`Could not restore business state: ${e.message}`))
  }, [])

  const stepTitle = step === 0 ? 'Create your business assistant' : step === 1 ? 'Add your business knowledge' : 'Your knowledge base is ready'

  async function chooseCategory(item) {
    setError(''); setLoading(true)
    try { const categoryForm = await api.form(item.id); setCategory(item); setForm(categoryForm); setAnswers({}) }
    catch (e) { setError(e.message) }
    finally { setLoading(false) }
  }
  async function submitProfile(event) {
    event.preventDefault(); setError(''); setLoading(true)
    try {
      const result = await api.saveProfile({ business_id: storedId() || undefined, category_id: category.id, profile: answers })
      localStorage.setItem('multibiz.businessId', result.business_id); localStorage.setItem('multibiz.businessName', result.business_name); localStorage.setItem('multibiz.category', category.id)
      setBusiness(result); setStep(1)
    } catch (e) { setError(e.message) }
    finally { setLoading(false) }
  }
  function acceptFile(candidate) {
    setError('')
    if (!candidate) return
    if (!/\.(pdf|xlsx|xls|csv)$/i.test(candidate.name)) { setError('Choose a PDF, XLSX, XLS, or CSV file.'); return }
    if (candidate.size > 25 * 1024 * 1024) { setError('Files must be 25 MB or smaller.'); return }
    setFile(candidate)
  }
  async function uploadFile() {
    if (!file || !business?.business_id) return
    setLoading(true); setError(''); setDocument({ status: 'processing', filename: file.name })
    try { const result = await api.upload(business.business_id, file); setDocument(result); setReady(true); setFile(null); setStep(2) }
    catch (e) {
      try { const status = await api.status(business.business_id); setDocument(status); setReady(Boolean(status.ready_for_query)); setStep(status.ready_for_query ? 2 : 1) }
      catch { setDocument({ status: 'error', filename: file.name }); setReady(false) }
      setError(e.message)
    }
    finally { setLoading(false) }
  }
  async function ask(event) {
    event.preventDefault(); const prompt = question.trim()
    if (!prompt || busy || !business) return
    setQuestion(''); setBusy(true); setError('')
    const item = { question: prompt, pending: true }
    setMessages((current) => [...current, item])
    try {
      const result = await api.query(business.business_id, prompt)
      setMessages((current) => current.map((m, i) => i === current.length - 1 ? { question: prompt, answer: result.answer, sources: result.sources } : m))
    } catch (e) { setMessages((current) => current.map((m, i) => i === current.length - 1 ? { question: prompt, error: e.message } : m)) }
    finally { setBusy(false) }
  }
  function resetUpload() { setReady(false); setDocument(null); setFile(null); setMessages([]); setStep(1) }

  return <div className="app-shell">
    <header className="topbar"><a className="brand" href="#" onClick={(e) => e.preventDefault()}><span className="brand-mark"><Layers3 size={19}/></span><span>multi<span>biz</span></span><span className="brand-tag">AI KNOWLEDGE</span></a><div className="top-right"><span className="secure-dot"/>Your data stays yours<CircleHelp size={17}/></div></header>
    <main className="main-wrap">
      <div className="page-heading"><div><div className="eyebrow"><span>YOUR KNOWLEDGE, MADE USEFUL</span><i/></div><h1>{stepTitle}</h1><p>{step === 0 ? 'Build an assistant that knows your business inside and out.' : step === 1 ? 'Add a few details, then upload the document you already have.' : 'Ask questions and see what your assistant can answer.'}</p></div><div className="heading-spark"><Sparkles size={21}/></div></div>
      <div className="stepper">{STEPS.map((label, i) => <div className={`step-item ${i < step ? 'complete' : ''} ${i === step ? 'active' : ''}`} key={label}><div className="step-number">{i < step ? <Check size={14}/> : `0${i + 1}`}</div><span>{label}</span><div className="step-line"/></div>)}</div>
      {error && <div className="alert" role="alert"><CircleHelp size={17}/><span>{error}</span><button onClick={() => setError('')} aria-label="Dismiss"><X size={15}/></button></div>}

      {step === 0 && <section className="workspace-card onboarding">
        {!category ? <><div className="section-top"><div><span className="section-kicker">STEP 01 Â· BUSINESS TYPE</span><h2>What kind of business do you run?</h2><p>Weâ€™ll tailor a few questions to your work.</p></div><span className="section-count">4 options</span></div><div className="category-grid">{categories.map((item, i) => { const Icon = [Store, WandSparkles, Layers3, HeartPulse][i]; return <button key={item.id} className="category-card" onClick={() => chooseCategory(item)} disabled={loading}><span className={`category-icon ci-${item.id}`}><Icon size={21}/></span><span className="category-copy"><strong>{item.name}</strong><small>{item.description}</small></span><ChevronRight size={18} className="category-arrow"/></button> })}</div><div className="card-footnote"><ShieldCheck size={16}/>Your business information is kept separate from other businesses.</div></> : <><button className="back-link" onClick={() => { setCategory(null); setForm(null) }}><ArrowLeft size={15}/> All business types</button><div className="section-top form-top"><div><span className="section-kicker">STEP 01 Â· {category.name.toUpperCase()}</span><h2>Tell us a little about your business</h2><p>These details help your assistant answer with context.</p></div><span className="category-icon ci-selected">{category.icon}</span></div><form className="profile-form" onSubmit={submitProfile}>{form?.fields.map((field) => <label className={`field ${field.type === 'textarea' ? 'field-wide' : ''}`} key={field.name}><span>{field.label}{field.required && <b> *</b>}</span>{field.type === 'textarea' ? <textarea required={field.required} rows={3} value={answers[field.name] || ''} onChange={(e) => setAnswers({ ...answers, [field.name]: e.target.value })} placeholder="Add a short, helpful answerâ€¦"/> : <input required={field.required} value={answers[field.name] || ''} onChange={(e) => setAnswers({ ...answers, [field.name]: e.target.value })} placeholder="Type your answer"/>}</label>)}<div className="form-actions"><span className="required-note">* Required fields</span><button className="button-primary" disabled={loading}>{loading ? <LoaderCircle className="spin" size={17}/> : null}Save and continue <ArrowRight size={16}/></button></div></form></>}
      </section>}

      {step === 1 && <section className="workspace-card upload-layout"><div className="upload-main"><div className="section-top"><div><span className="section-kicker">STEP 02 Â· YOUR DOCUMENT</span><h2>Upload your business knowledge</h2><p>Product catalogs, service details, and business documents are all welcome.</p></div><span className="document-badge"><FileText size={19}/></span></div><div className={`dropzone ${dragging ? 'dragging' : ''} ${file ? 'has-file' : ''}`} onDragOver={(e) => { e.preventDefault(); setDragging(true) }} onDragLeave={() => setDragging(false)} onDrop={(e) => { e.preventDefault(); setDragging(false); acceptFile(e.dataTransfer.files?.[0]) }}><input id="file-picker" type="file" accept=".pdf,.xlsx,.xls,.csv" onChange={(e) => acceptFile(e.target.files?.[0])}/><label htmlFor="file-picker" className="drop-label"><span className="upload-icon"><CloudUpload size={23}/></span><strong>Drop your file here, or <em>browse</em></strong><small>PDF, Excel, or CSV Â· Up to 25 MB</small></label></div>{file && <div className="file-row"><span className="file-icon">{file.name.toLowerCase().endsWith('.pdf') ? <FileText size={20}/> : <FileSpreadsheet size={20}/>}</span><span className="file-meta"><b>{file.name}</b><small>{prettySize(file.size)} Â· Ready to upload</small></span><span className="file-ready"><CheckCircle2 size={16}/>Ready</span><button className="icon-button" onClick={() => setFile(null)} aria-label="Remove file"><X size={16}/></button></div>}{document?.status === 'processing' && <div className="processing-row"><LoaderCircle className="spin" size={18}/>Processing {document.filename}â€¦</div>}<div className="upload-actions"><button className="button-quiet" onClick={() => { if (document?.status === 'ready') { setStep(2) } else { setStep(0); setCategory(null) } }}><ArrowLeft size={15}/> Back</button><button className="button-primary" disabled={!file || loading} onClick={uploadFile}>{loading ? <LoaderCircle className="spin" size={17}/> : <CloudUpload size={17}/>}Upload and process</button></div><div className="privacy-note"><ShieldCheck size={16}/><span>Your document is processed privately for this business assistant. Images are saved and counted, but this text-only MVP does not interpret image contents.</span></div></div></section>}

      {step === 2 && <section className="dashboard-grid"><div className="workspace-card knowledge-card"><div className="section-top"><div><span className="section-kicker">KNOWLEDGE BASE</span><h2>{business?.business_name || 'Your business'}</h2><p>{categories.find((c) => c.id === (business?.category_id || localStorage.getItem('multibiz.category')))?.name || 'Business assistant'}</p></div><span className="status-pill"><i/>{document?.status === 'error' && ready ? 'Ready · update failed' : document?.status === 'processing' && ready ? 'Updating · previous version ready' : ready ? 'Ready' : document?.status || 'Setup needed'}</span></div><div className="doc-summary"><span className="doc-file-icon">{document?.filename?.toLowerCase().endsWith('.pdf') ? <FileText size={20}/> : <FileSpreadsheet size={20}/>}</span><span className="doc-details"><b>{document?.filename || 'No document uploaded yet'}</b><small>{document?.status === 'ready' ? 'Processed successfully' : document?.status === 'error' && ready ? `Latest upload failed: ${document.error || 'see error details'}. Previous indexed version remains available.` : document?.status === 'processing' && ready ? 'Update processing; previous indexed version remains available.' : document?.status === 'error' ? `Processing failed: ${document.error || 'please try again'}` : document?.status === 'processing' ? 'Processing document…' : 'Upload a file to build your knowledge base'}</small></span>{ready && <CheckCircle2 className="green-check" size={19}/>}</div><div className="stats-row"><div><strong>{document?.page_count ?? 0}</strong><small>PDF pages</small></div><div><strong>{document?.sheet_count ?? 0}</strong><small>Sheets</small></div><div><strong>{document?.chunk_count ?? 0}</strong><small>Text chunks</small></div><div><strong>{document?.image_count ?? 0}</strong><small>Images found</small></div></div><div className="dashboard-actions"><button className="button-quiet" onClick={resetUpload}><Paperclip size={16}/>{ready ? 'Replace document' : 'Upload a document'}</button>{ready && <span className="indexed-note"><CheckCircle2 size={15}/>Knowledge indexed</span>}</div>{document?.images_note && <p className="image-disclosure">{document.images_note}</p>}{document?.warnings?.map((warning) => <p className="image-disclosure" key={warning}>{warning}</p>)}</div>
        <div className="workspace-card chat-card"><div className="chat-head"><div><span className="section-kicker">TRY IT OUT</span><h2><span className="assistant-avatar"><Sparkles size={16}/></span>Your AI assistant</h2><p>Answers are grounded in your uploaded knowledge.</p></div><span className="online-dot" title="Assistant ready"/></div>{!ready ? <div className="chat-empty"><span className="empty-orbit"><MessageCircle size={24}/></span><b>Add a document first</b><small>Your assistant can answer once your knowledge base has been processed.</small></div> : <><div className="chat-thread">{messages.length === 0 ? <div className="chat-empty"><span className="empty-orbit"><MessageCircle size={24}/></span><b>Ask your business assistant</b><small>Try a question about your products, services, or business details.</small><button className="suggestion" onClick={() => setQuestion('What can you tell me about my business?')}>What can you tell me about my business? <ArrowRight size={13}/></button></div> : messages.map((m, i) => <div className="message-group" key={i}><div className="user-bubble">{m.question}</div><div className="assistant-response"><span className="tiny-avatar"><Sparkles size={13}/></span><div>{m.pending ? <span className="thinking"><i/><i/><i/></span> : m.error ? <p className="response-error">{m.error}</p> : <><p>{m.answer}</p>{m.sources?.length > 0 && <div className="sources"><span>RETRIEVED SOURCES</span>{m.sources.map((source, si) => <details key={si}><summary><FileText size={13}/>{source.document} <small>{source.page ? `Page ${source.page}` : source.location}{source.record_id ? ` · ${source.record_id}` : ""}</small></summary><blockquote>{source.excerpt}</blockquote></details>)}</div>}</>}</div></div></div>)}</div><form className="chat-composer" onSubmit={ask}><input aria-label="Ask a question" placeholder="Ask about your products or servicesâ€¦" value={question} onChange={(e) => setQuestion(e.target.value)}/><button disabled={!question.trim() || busy} aria-label="Send question">{busy ? <LoaderCircle className="spin" size={17}/> : <Send size={17}/>}</button></form><div className="chat-disclaimer"><ShieldCheck size={13}/>Answers can only use this businessâ€™s indexed knowledge.</div></>}</div></section>}
      <footer className="page-footer"><span>MultiBiz RAG <i>Â·</i> A simple home for your business knowledge</span><span><Clock3 size={13}/> Built to keep things clear</span></footer>
    </main>
  </div>
}
