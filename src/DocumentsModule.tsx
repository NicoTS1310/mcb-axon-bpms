import { useEffect, useState } from 'react'
import { AlertCircle, Check, Download, FileText, Image, LoaderCircle, UploadCloud, X } from 'lucide-react'

type StoredDocument = { id: number; filename: string; content_type: string; size_bytes: number; sha256: string; created_at: string }
type Preview = { filename: string; content_type: string; url: string }

function formatSize(bytes: number) {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

export default function DocumentsModule({ token }: { token: string }) {
  const [documents, setDocuments] = useState<StoredDocument[]>([])
  const [loading, setLoading] = useState(true)
  const [uploading, setUploading] = useState(false)
  const [dragging, setDragging] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [preview, setPreview] = useState<Preview | null>(null)

  async function refreshDocuments() {
    const response = await fetch('/api/documents', { headers: { Authorization: `Bearer ${token}` } })
    if (!response.ok) throw new Error('No se pudo cargar la lista de documentos')
    setDocuments(await response.json() as StoredDocument[])
  }

  useEffect(() => {
    let active = true
    fetch('/api/documents', { headers: { Authorization: `Bearer ${token}` } })
      .then(async (response) => {
        if (!response.ok) throw new Error('No se pudo cargar la lista de documentos')
        return response.json() as Promise<StoredDocument[]>
      })
      .then((items) => { if (active) setDocuments(items) })
      .catch((issue) => { if (active) setError(issue instanceof Error ? issue.message : 'Error al cargar documentos') })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [token])

  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview.url) }, [preview])

  async function uploadFiles(files: FileList | File[]) {
    if (!files.length) return
    setUploading(true)
    setError('')
    setNotice('')
    let uploaded = 0
    const failures: string[] = []
    for (const file of Array.from(files)) {
      const form = new FormData()
      form.append('file', file)
      try {
        const response = await fetch('/api/documents', { method: 'POST', headers: { Authorization: `Bearer ${token}` }, body: form })
        if (!response.ok) {
          const result = await response.json().catch(() => null)
          throw new Error(result?.detail ?? 'Falló la carga')
        }
        uploaded += 1
      } catch (issue) {
        failures.push(`${file.name}: ${issue instanceof Error ? issue.message : 'falló la carga'}`)
      }
    }
    try { await refreshDocuments() } catch (issue) { failures.push(issue instanceof Error ? issue.message : 'No se actualizó la lista') }
    setUploading(false)
    if (failures.length) setError(failures.join(' · '))
    if (uploaded) setNotice(`${uploaded} ${uploaded === 1 ? 'archivo cargado' : 'archivos cargados'}`)
  }

  async function openDocument(document: StoredDocument) {
    setError('')
    try {
      const response = await fetch(`/api/documents/${document.id}/file`, { headers: { Authorization: `Bearer ${token}` } })
      if (!response.ok) throw new Error('No se pudo abrir el documento')
      const blob = await response.blob()
      const url = URL.createObjectURL(blob)
      if (['application/pdf', 'image/png', 'image/jpeg', 'image/webp'].includes(document.content_type)) {
        setPreview({ filename: document.filename, content_type: document.content_type, url })
      } else {
        const link = window.document.createElement('a')
        link.href = url
        link.download = document.filename
        link.click()
        URL.revokeObjectURL(url)
      }
    } catch (issue) { setError(issue instanceof Error ? issue.message : 'No se pudo abrir el documento') }
  }

  return <section className="documents-module">
    <div className={`upload-zone ${dragging ? 'is-dragging' : ''}`} onDragOver={(event) => { event.preventDefault(); setDragging(true) }} onDragLeave={() => setDragging(false)} onDrop={(event) => { event.preventDefault(); setDragging(false); void uploadFiles(event.dataTransfer.files) }}>
      <span className="upload-icon"><UploadCloud size={22} /></span>
      <div><h2>Agregar documentos</h2><p>Arrastra aquí archivos o selecciónalos desde tu equipo.</p><small>PDF, PNG, JPG o WebP · máximo 25 MB por archivo</small></div>
      <label className="primary-button upload-button">{uploading ? <LoaderCircle size={16} className="spin" /> : <UploadCloud size={16} />}Seleccionar archivos<input type="file" accept=".pdf,.png,.jpg,.jpeg,.webp" multiple disabled={uploading} onChange={(event) => { if (event.target.files) void uploadFiles(event.target.files); event.target.value = '' }} /></label>
    </div>
    {error && <div className="notice-error"><AlertCircle size={16} />{error}<button onClick={() => setError('')} aria-label="Cerrar aviso">×</button></div>}
    {notice && <div className="upload-notice"><Check size={15} />{notice}<button onClick={() => setNotice('')} aria-label="Cerrar aviso"><X size={14} /></button></div>}
    <div className="documents-toolbar"><div><p className="eyebrow">ARCHIVO DEL ESPACIO</p><h2>Documentos cargados</h2></div><span>{documents.length} archivos</span></div>
    {loading ? <div className="documents-empty"><LoaderCircle className="spin" size={20} />Cargando documentos</div> : documents.length ? <div className="documents-list">{documents.map((document) => <article className="document-row" key={document.id}><span className="document-icon">{document.content_type.startsWith('image/') ? <Image size={18} /> : <FileText size={18} />}</span><div className="document-info"><strong>{document.filename}</strong><span>{formatSize(document.size_bytes)} · {new Intl.DateTimeFormat('es', { dateStyle: 'medium' }).format(new Date(document.created_at))}</span></div><button className="icon-button" onClick={() => openDocument(document)} title="Abrir documento" aria-label={`Abrir ${document.filename}`}><Download size={16} /></button></article>)}</div> : <div className="documents-empty"><FileText size={22} /><strong>Aún no hay documentos</strong><span>Los archivos que cargues aparecerán aquí.</span></div>}
    {preview && <div className="document-viewer"><div className="document-viewer-heading"><strong>{preview.filename}</strong><button className="icon-button" onClick={() => setPreview(null)} aria-label="Cerrar documento"><X size={16} /></button></div>{preview.content_type.startsWith('image/') ? <img src={preview.url} alt={preview.filename} /> : <iframe src={preview.url} title={preview.filename} />}</div>}
    <p className="storage-note">Los documentos se guardan en el almacenamiento privado de AXON. La conexión con la carpeta de Google Drive se añadirá cuando esté definida.</p>
  </section>
}