import { getAsientos, type AsientoContable } from '../../api/contabilidad';
import { exportarExcel, exportarPdf, fmtFecha, type Celda } from './formatoContable';

const ENCABEZADO = ['Fecha', 'Asiento', 'Diario', 'Estado', 'Descripción', 'Código', 'Cuenta', 'Debe', 'Haber'];
const POR_PAGINA = 100;
const MAX_ASIENTOS = 10000;

/** Todo el libro diario del filtro (no solo la página visible), en orden cronológico. */
export async function exportarDiario(
  formato: 'excel' | 'pdf', filtro: Omit<Parameters<typeof getAsientos>[0], 'page' | 'limit'>, periodo: string,
) {
  const primera = await getAsientos({ ...filtro, page: 1, limit: POR_PAGINA });
  if (primera.total === 0) throw new Error('No hay asientos en este período.');
  if (primera.total > MAX_ASIENTOS) {
    throw new Error(`Son ${primera.total} asientos. Elige un período más corto (máximo ${MAX_ASIENTOS}).`);
  }
  // Por id: si entra una venta mientras se exporta, las páginas se corren y un asiento podría repetirse.
  const porId = new Map<string, AsientoContable>(primera.items.map(a => [a.id, a]));
  for (let page = 2; page <= primera.pages; page++) {
    (await getAsientos({ ...filtro, page, limit: POR_PAGINA })).items.forEach(a => porId.set(a.id, a));
  }
  const asientos = [...porId.values()].sort((a, b) => a.fecha.localeCompare(b.fecha) || a.numero - b.numero);
  const filas: Celda[][] = asientos.flatMap(a => a.lineas.map((l): Celda[] => [
    fmtFecha(a.fecha), a.codigo ?? `#${a.numero}`, a.diario, a.reversa_de_id ? 'CONTRAASIENTO' : a.estado,
    a.descripcion, l.cuenta_codigo, l.cuenta_nombre, l.debe, l.haber,
  ]));
  const suma = (campo: 'total_debe' | 'total_haber') => Math.round(asientos.reduce((t, a) => t + a[campo], 0) * 100) / 100;
  filas.push(['', '', '', '', 'TOTAL', '', '', suma('total_debe'), suma('total_haber')]);
  if (formato === 'excel') await exportarExcel('Libro Diario', [{ nombre: 'Libro Diario', encabezado: ENCABEZADO, filas }]);
  else await exportarPdf('Libro Diario', periodo, ENCABEZADO, filas);
}
