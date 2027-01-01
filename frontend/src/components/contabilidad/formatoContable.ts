// Formato y exportación compartidos por los reportes contables.

export const formatBs = (num: number) =>
  `Bs. ${num.toLocaleString('es-BO', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

export const formatMonto = (num: number) =>
  num === 0 ? '' : num.toLocaleString('es-BO', { minimumFractionDigits: 2, maximumFractionDigits: 2 });

// Mongo devuelve fechas UTC sin zona: se interpretan como UTC y se muestran en La Paz.
const aDate = (iso: string) => new Date(iso.endsWith('Z') || iso.includes('+') ? iso : `${iso}Z`);

export const fmtFechaHora = (iso: string) =>
  aDate(iso).toLocaleString('es-BO', {
    timeZone: 'America/La_Paz', year: 'numeric', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit',
  });

export const fmtFecha = (iso: string) =>
  aDate(iso).toLocaleDateString('es-BO', { timeZone: 'America/La_Paz', year: 'numeric', month: '2-digit', day: '2-digit' });

/** "YYYY-MM-DD" → "DD/MM/YYYY" sin pasar por zonas horarias. */
export const fmtDia = (dia: string | null | undefined) => {
  if (!dia) return '—';
  const [y, m, d] = dia.split('-');
  return `${d}/${m}/${y}`;
};

export const hoyBolivia = () => new Date().toLocaleDateString('en-CA', { timeZone: 'America/La_Paz' });

export type Celda = string | number;

export interface HojaExport {
  nombre: string;
  encabezado: string[];
  filas: Celda[][];
}

// Una glosa como "=HYPERLINK(...)" se ejecutaría como fórmula al abrir el Excel.
const sinFormula = (c: Celda): Celda =>
  typeof c === 'string' && /^[=+\-@\t\r]/.test(c) ? `'${c}` : c;

const nombreArchivo = (base: string, ext: string) =>
  `${base.replace(/[^\w-]+/g, '_')}_${hoyBolivia()}.${ext}`;

export async function exportarExcel(base: string, hojas: HojaExport[]) {
  const XLSX = await import('xlsx');
  const libro = XLSX.utils.book_new();
  hojas.forEach(h => {
    const hoja = XLSX.utils.aoa_to_sheet([h.encabezado, ...h.filas.map(f => f.map(sinFormula))]);
    XLSX.utils.book_append_sheet(libro, hoja, h.nombre.slice(0, 31));
  });
  XLSX.writeFile(libro, nombreArchivo(base, 'xlsx'));
}

export async function exportarPdf(titulo: string, subtitulo: string, encabezado: string[], filas: Celda[][]) {
  const jsPDF = (await import('jspdf')).default;
  const autoTable = (await import('jspdf-autotable')).default;
  const doc = new jsPDF({ orientation: encabezado.length > 5 ? 'landscape' : 'portrait', unit: 'mm', format: 'a4' });
  doc.setFontSize(14);
  doc.text(titulo, 14, 16);
  doc.setFontSize(9);
  doc.setTextColor(100);
  doc.text(subtitulo, 14, 22);
  autoTable(doc, {
    startY: 27,
    head: [encabezado],
    body: filas.map(f => f.map(c => (typeof c === 'number' ? formatMonto(c) : c))),
    styles: { fontSize: 8, cellPadding: 1.5 },
    headStyles: { fillColor: [55, 65, 81] },
    columnStyles: Object.fromEntries(
      encabezado.map((_, i) => [i, typeof filas[0]?.[i] === 'number' ? { halign: 'right' as const } : {}]),
    ),
  });
  doc.save(nombreArchivo(titulo, 'pdf'));
}
