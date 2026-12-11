import { useEffect, useMemo, useState } from 'react'
import { AlertCircle, Archive, ArrowUpRight, Check, Download, FileText, Inbox, LoaderCircle, LogOut, Mail, Paperclip, Search, ShieldCheck, Sparkles, UserRound, X } from 'lucide-react'
import DocumentsModule from './DocumentsModule'

type Category = 'solicitudes' | 'documentos' | 'general'
type View = 'todos' | Category
type Attachment = { id: string; name: string; content_type: string; size_bytes: number }
type Message = { id: string; sender: string; subject: string; snippet: string; received_at: string; category: Category; unread: boolean; has_attachments: boolean; attachments?: Attachment[] }
type User = { id: number; email: string; role: string }
type InboxData = { connected: boolean; email: string | null; messages: Message[] }
type AttachmentPreview = { name: string; content_type: string; url: string }
const names: Record<View, string> = { todos: 'Todos los correos', solicitudes: 'Solicitudes', documentos: 'Documentos', general: 'General' }
const icons = { todos: Inbox, solicitudes: Sparkles, documentos: FileText, general: Archive }

async function api<T>(path: string, token: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, { ...init, headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json', ...init?.headers } })
  if (!response.ok) { const data = await response.json().catch(() => null); throw new Error(data?.detail ?? 'Ocurrió un error inesperado') }
  return response.json() as Promise<T>
}
function initials(value: string) { return value.split(/[\s@._-]+/).filter(Boolean).slice(0, 2).map((part) => part[0]).join('').toUpperCase() }
function dateLabel(value: string) {
  if (!value) return ''
  const date = new Date(value)
  return date.toDateString() === new Date().toDateString() ? new Intl.DateTimeFormat('es', { hour: '2-digit', minute: '2-digit' }).format(date) : new Intl.DateTimeFormat('es', { day: 'numeric', month: 'short' }).format(date)
}

export default function App() {
  const [token, setToken] = useState(() => localStorage.getItem('axon_token') ?? '')
  const [user, setUser] = useState<User | null>(null)
  const [inbox, setInbox] = useState<InboxData>({ connected: false, email: null, messages: [] })
  const [view, setView] = useState<View>('todos')
  const [provider, setProvider] = useState<'google' | 'outlook'>('google')
  const [module, setModule] = useState<'mail' | 'documents'>('mail')
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [attachmentItems, setAttachmentItems] = useState<Attachment[]>([])
  const [attachmentsLoading, setAttachmentsLoading] = useState(false)
  const [attachmentPreview, setAttachmentPreview] = useState<AttachmentPreview | null>(null)
  const [search, setSearch] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [refreshing, setRefreshing] = useState(false)

  async function loadInbox(currentToken: string, source: 'google' | 'outlook' = provider) {
    setRefreshing(true)
    try {
      const data = await api<InboxData>(`/api/${source === 'google' ? 'gmail' : 'outlook'}/messages`, currentToken)
      setInbox(data)
      setSelectedId((id) => id && data.messages.some((item) => item.id === id) ? id : data.messages[0]?.id ?? null)
    } catch (issue) { setError(issue instanceof Error ? issue.message : 'No se pudieron cargar los correos') }
    finally { setRefreshing(false) }
  }

  useEffect(() => {
    if (!token) return
    let active = true
    api<User>('/api/auth/me', token).then((value) => { if (active) setUser(value) }).catch(() => {
      if (active) { localStorage.removeItem('axon_token'); setToken('') }
    })
    const params = new URLSearchParams(location.search)
    if (params.get('gmail') === 'connected') { setProvider('google'); history.replaceState({}, '', location.pathname) }
    if (params.get('connected') === 'outlook') { setProvider('outlook'); history.replaceState({}, '', location.pathname) }
    return () => { active = false }
  }, [token])

  useEffect(() => {
    if (token && module === 'mail') void loadInbox(token, provider)
  }, [token, provider, module])

  const visible = useMemo(() => inbox.messages.filter((message) => {
    const query = search.trim().toLocaleLowerCase()
    return (view === 'todos' || message.category === view) && (!query || `${message.sender} ${message.subject} ${message.snippet}`.toLocaleLowerCase().includes(query))
  }), [inbox.messages, search, view])
  const selected = visible.find((item) => item.id === selectedId) ?? visible[0]
  const unread = inbox.messages.filter((item) => item.unread).length

  useEffect(() => {
    setAttachmentPreview(null)
    if (!selected?.has_attachments) { setAttachmentItems([]); return }
    if (provider === 'google') { setAttachmentItems(selected.attachments ?? []); return }
    let active = true
    setAttachmentsLoading(true)
    api<Attachment[]>(`/api/outlook/messages/${encodeURIComponent(selected.id)}/attachments`, token)
      .then((items) => { if (active) setAttachmentItems(items) })
      .catch((issue) => { if (active) setError(issue instanceof Error ? issue.message : 'No se pudieron cargar los adjuntos') })
      .finally(() => { if (active) setAttachmentsLoading(false) })
    return () => { active = false }
  }, [provider, selected?.id, selected?.has_attachments, token])

  useEffect(() => () => {
    if (attachmentPreview) URL.revokeObjectURL(attachmentPreview.url)
  }, [attachmentPreview])

  async function signIn(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError('')
    try {
      const response = await fetch('/api/auth/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ email, password }) })
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail ?? 'No se pudo iniciar sesión')
      localStorage.setItem('axon_token', data.access_token); setToken(data.access_token); setPassword('')
    } catch (issue) { setError(issue instanceof Error ? issue.message : 'No se pudo iniciar sesión') }
    finally { setBusy(false) }
  }
  async function connectProvider(source: 'google' | 'outlook') {
    setBusy(true); setError('')
    try { const path = source === 'google' ? 'gmail' : 'outlook'; const result = await api<{ authorization_url: string }>(`/api/${path}/connect`, token); location.assign(result.authorization_url) }
    catch (issue) { setError(issue instanceof Error ? issue.message : 'No se pudo conectar'); setBusy(false) }
  }
  async function openAttachment(attachment: Attachment) {
    setError('')
    try {
      const source = provider === 'google' ? 'gmail' : 'outlook'
      const response = await fetch(`/api/${source}/messages/${encodeURIComponent(selected!.id)}/attachments/${encodeURIComponent(attachment.id)}`, { headers: { Authorization: `Bearer ${token}` } })
      if (!response.ok) { const result = await response.json().catch(() => null); throw new Error(result?.detail ?? 'No se pudo abrir el adjunto') }
      const blob = await response.blob()
      const url = URL.createObjectURL(blob)
      if (['application/pdf', 'image/png', 'image/jpeg', 'image/gif', 'image/webp'].includes(blob.type || attachment.content_type)) {
        setAttachmentPreview({ name: attachment.name, content_type: blob.type || attachment.content_type, url })
      } else {
        const link = document.createElement('a')
        link.href = url
        link.download = attachment.name
        link.click()
        URL.revokeObjectURL(url)
      }
    } catch (issue) { setError(issue instanceof Error ? issue.message : 'No se pudo abrir el adjunto') }
  }
  function signOut() { localStorage.removeItem('axon_token'); setToken(''); setUser(null); setInbox({ connected: false, email: null, messages: [] }) }

  if (!token || !user) return <main className="login-screen">
    <section className="login-panel"><div className="brand-lockup"><span className="brand-mark"><AxonMark /></span>AXON</div>
      <div className="login-copy"><p className="eyebrow">ESPACIO DE TRABAJO</p><h1>Todo lo importante,<br /><em>en un mismo lugar.</em></h1><p className="login-description">Accede a la bandeja de gestión de AXON con las credenciales asignadas por tu administrador.</p></div>
      <form className="login-form" onSubmit={signIn}><label htmlFor="email">Correo de trabajo</label><input id="email" type="email" autoComplete="username" placeholder="nombre@empresa.com" value={email} onChange={(event) => setEmail(event.target.value)} required /><label htmlFor="password">Contraseña</label><input id="password" type="password" autoComplete="current-password" placeholder="Tu contraseña" value={password} onChange={(event) => setPassword(event.target.value)} required />{error && <p className="form-error"><AlertCircle size={15} />{error}</p>}<button className="primary-button login-submit" disabled={busy}>{busy && <LoaderCircle className="spin" size={16} />}Entrar al espacio<ArrowUpRight size={17} /></button></form>
      <div className="login-foot"><ShieldCheck size={16} />Acceso privado para el equipo</div>
    </section><aside className="login-art"><div className="orbit orbit-one" /><div className="orbit orbit-two" /><div className="art-caption"><span>AXON / 01</span><span>OPERACIONES, EN ORDEN</span></div><div className="art-center"><AxonMark /><span>Claridad<br />en cada flujo.</span></div><div className="art-coordinate">19° 26' N<br />99° 08' W</div></aside>
  </main>

  return <main className="app-shell">
    <aside className="sidebar"><div className="sidebar-brand"><span className="brand-mark"><AxonMark /></span>AXON<span className="workspace-chip">INTERNO</span></div><div className="workspace-label">ESPACIO DE TRABAJO</div>
      <nav className="module-nav" aria-label="Módulos"><button className={`nav-item ${module === 'mail' ? 'is-active' : ''}`} onClick={() => { setModule('mail'); setError('') }}><Mail size={17} /><span>Correo</span></button><button className={`nav-item ${module === 'documents' ? 'is-active' : ''}`} onClick={() => { setModule('documents'); setError('') }}><FileText size={17} /><span>Cargar documentos</span></button></nav>
      {module === 'mail' && <nav className="mail-nav" aria-label="Categorías de correo">{(['todos', 'solicitudes', 'documentos', 'general'] as View[]).map((item) => { const Icon = icons[item]; const count = item === 'todos' ? inbox.messages.length : inbox.messages.filter((message) => message.category === item).length; return <button key={item} className={`nav-item ${view === item ? 'is-active' : ''}`} onClick={() => setView(item)}><Icon size={17} /><span>{names[item]}</span>{count > 0 && <span className="nav-count">{count}</span>}</button> })}</nav>}
      <div className="sidebar-bottom"><div className={`connection-card ${inbox.connected ? 'is-connected' : ''}`}><span className="connection-indicator" /><div><strong>{inbox.connected ? `${provider === 'google' ? 'Google' : 'Outlook'} conectado` : 'Correo sin conectar'}</strong><span>{inbox.email ?? 'Conecta tu cuenta'}</span></div></div><button className="profile-row" onClick={signOut} title="Cerrar sesión"><span className="profile-avatar"><UserRound size={17} /></span><span className="profile-text"><strong>{user.email.split('@')[0]}</strong><small>{user.role === 'super_admin' ? 'Super administrador' : user.role === 'admin' ? 'Administrador' : 'Equipo AXON'}</small></span><LogOut size={16} /></button></div>
    </aside>
    <section className="mail-workspace"><header className="topbar"><div className="breadcrumb"><span>{module === 'mail' ? 'Correo' : 'Espacio de trabajo'}</span><span>/</span><strong>{module === 'mail' ? names[view] : 'Documentos'}</strong></div><div className="topbar-right"><span className="secure-label"><ShieldCheck size={15} />{module === 'mail' ? 'Solo lectura' : 'Archivos privados'}</span><span className="user-dot">{initials(user.email)}</span></div></header>
      {module === 'mail' ? <><div className="inbox-heading"><div><p className="eyebrow">CENTRO DE COMUNICACIONES</p><h1>{names[view]}</h1><p className="heading-subtitle">{inbox.connected ? `${inbox.email} · ${unread} sin leer` : `Conecta tu cuenta de ${provider === 'google' ? 'Google' : 'Outlook'} para centralizar solicitudes.`}</p></div><div className="heading-actions"><div className="provider-switch" role="group" aria-label="Proveedor de correo"><button type="button" className={`provider-option ${provider === 'google' ? 'is-active' : ''}`} aria-pressed={provider === 'google'} onClick={() => { setProvider('google'); setError('') }}><GoogleMark />Google</button><button type="button" className={`provider-option ${provider === 'outlook' ? 'is-active' : ''}`} aria-pressed={provider === 'outlook'} onClick={() => { setProvider('outlook'); setError('') }}><Mail size={15} />Outlook</button></div>{inbox.connected && <button className="icon-button" title="Actualizar bandeja" onClick={() => loadInbox(token)} disabled={refreshing}><LoaderCircle size={17} className={refreshing ? 'spin' : ''} /></button>}</div></div></> : <div className="inbox-heading"><div><p className="eyebrow">ARCHIVO INTERNO</p><h1>Documentos</h1><p className="heading-subtitle">Carga formularios e imágenes para el trabajo del equipo.</p></div></div>}
      {error && <div className="notice-error"><AlertCircle size={16} />{error}<button onClick={() => setError('')} aria-label="Cerrar aviso">×</button></div>}
      {module === 'documents' ? <DocumentsModule token={token} /> : inbox.connected ? <div className="inbox-layout"><section className="message-column" aria-label="Lista de correos"><div className="list-toolbar"><div className="search-box"><Search size={16} /><input aria-label="Buscar correos" placeholder="Buscar remitente o asunto" value={search} onChange={(event) => setSearch(event.target.value)} /></div><span className="result-count">{visible.length} mensajes</span></div><div className="message-list">{visible.map((message) => <button key={message.id} className={`message-row ${selected?.id === message.id ? 'is-selected' : ''} ${message.unread ? 'is-unread' : ''}`} onClick={() => setSelectedId(message.id)}><span className={`sender-avatar avatar-${message.category}`}>{initials(message.sender)}</span><span className="message-main"><span className="message-sender">{message.sender}</span><span className="message-subject">{message.subject}</span><span className="message-snippet">{message.snippet || 'Sin vista previa disponible'}</span></span><span className="message-meta"><time>{dateLabel(message.received_at)}</time>{message.has_attachments && <Paperclip size={14} />}</span><span className={`category-mark mark-${message.category}`} /></button>)}{visible.length === 0 && <div className="empty-list"><Inbox size={25} /><strong>{search ? 'Sin coincidencias' : 'Bandeja despejada'}</strong><span>{search ? 'Prueba con otro término.' : 'No hay correos en esta categoría.'}</span></div>}</div></section>
        <aside className="detail-column" aria-label="Vista previa del correo">{selected ? <><div className="detail-toolbar"><span>VISTA PREVIA</span><span className={`category-pill pill-${selected.category}`}>{names[selected.category]}</span></div><article className="message-detail"><div className="detail-date">{new Intl.DateTimeFormat('es', { dateStyle: 'long', timeStyle: 'short' }).format(new Date(selected.received_at))}</div><h2>{selected.subject}</h2><div className="sender-detail"><span className={`sender-avatar avatar-${selected.category}`}>{initials(selected.sender)}</span><div><strong>{selected.sender}</strong><span>Recibido en {inbox.email}</span></div></div><div className="preview-body"><p>{selected.snippet || 'Vista previa del correo.'}</p><p className="read-only-note"><ShieldCheck size={15} />Vista previa segura. El contenido completo permanece en el proveedor de correo.</p></div>{selected.has_attachments && <section className="attachments-panel"><div className="attachments-heading"><strong><Paperclip size={15} />Adjuntos</strong>{attachmentsLoading && <LoaderCircle size={15} className="spin" />}</div>{attachmentItems.map((attachment) => <button className="attachment-item" key={attachment.id} onClick={() => openAttachment(attachment)}><FileText size={15} /><span>{attachment.name}</span><Download size={14} /></button>)}{!attachmentsLoading && attachmentItems.length === 0 && <span className="attachment-empty">No se encontraron archivos disponibles.</span>}</section>}{attachmentPreview && <section className="attachment-preview"><div className="attachment-preview-heading"><strong>{attachmentPreview.name}</strong><button className="icon-button" onClick={() => setAttachmentPreview(null)} aria-label="Cerrar vista previa"><X size={15} /></button></div>{attachmentPreview.content_type.startsWith('image/') ? <img src={attachmentPreview.url} alt={attachmentPreview.name} /> : <iframe src={attachmentPreview.url} title={attachmentPreview.name} />}</section>}<div className="detail-footer"><Check size={15} />Organizado automáticamente · revisa la categoría</div></article></> : <div className="detail-empty"><Mail size={24} /><span>Selecciona un correo<br />para ver su resumen.</span></div>}</aside>
      </div> : <section className="connect-empty"><div className="connect-icon">{provider === 'google' ? <GoogleMark /> : <Mail size={23} />}</div><div className="connect-copy"><p className="eyebrow">PRIMER PASO</p><h2>Conecta tu bandeja de trabajo</h2><p>AXON leerá correos de {provider === 'google' ? 'Gmail' : 'Outlook'} para organizarlos en solicitudes, documentos y otros mensajes. No enviamos ni modificamos correos.</p><div className="permission-note"><ShieldCheck size={16} />Permiso solicitado: lectura de correo. Puedes revocarlo desde tu cuenta.</div></div><button className="google-connect" onClick={() => connectProvider(provider)} disabled={busy}>{busy ? <LoaderCircle className="spin" size={16} /> : provider === 'google' ? <GoogleMark /> : <Mail size={16} />}Conectar con {provider === 'google' ? 'Google' : 'Outlook'}<ArrowUpRight size={16} /></button></section>}
      <footer className="app-footer"><span><span className="footer-status" />Sistema operativo</span><span>AXON · FASE INICIAL</span></footer>
    </section>
  </main>
}

function GoogleMark() { return <svg className="google-mark" viewBox="0 0 24 24" aria-hidden="true"><path fill="#4285F4" d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92a5.06 5.06 0 0 1-2.2 3.32v2.77h3.57c2.08-1.92 3.27-4.74 3.27-8.1Z"/><path fill="#34A853" d="M12 23c2.97 0 5.46-.98 7.28-2.65l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.15v2.84A11 11 0 0 0 12 23Z"/><path fill="#FBBC05" d="M5.84 14.11a6.6 6.6 0 0 1 0-4.22V7.05H2.15a11 11 0 0 0 0 9.9l3.69-2.84Z"/><path fill="#EA4335" d="M12 4.36c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 1.09 14.97 0 12 0A11 11 0 0 0 2.15 7.05l3.69 2.84c.87-2.6 3.3-4.53 6.16-4.53Z"/></svg> }

function AxonMark() { return <svg className="axon-mark" viewBox="0 0 64 48" aria-hidden="true"><g fill="none" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" strokeWidth="2.5"><path d="M10 24h17M27 24 49 8M27 24h25M27 24l21 16" /></g><g fill="currentColor"><circle cx="8" cy="24" r="4"/><circle cx="27" cy="24" r="4"/><circle cx="51" cy="7" r="4"/><circle cx="55" cy="24" r="4"/><circle cx="50" cy="41" r="4"/></g></svg> }