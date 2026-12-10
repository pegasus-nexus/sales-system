/** Helpers compartidos del módulo de contabilidad. */

/** Formatea un monto en Bs. (es-BO, 2 decimales). null/undefined/NaN -> "Bs. 0,00". */
export const formatBs = (value: number | string | null | undefined): string => {
  const n = typeof value === 'string' ? parseFloat(value) : value;
  const safe = typeof n === 'number' && Number.isFinite(n) ? n : 0;
  return `Bs. ${safe.toLocaleString('es-BO', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
};

/** Formato contable para egresos: siempre entre paréntesis y sin doble signo. */
export const formatBsParen = (value: number | string | null | undefined): string => {
  const n = typeof value === 'string' ? parseFloat(value) : value;
  const abs = typeof n === 'number' && Number.isFinite(n) ? Math.abs(n) : 0;
  return `(${formatBs(abs)})`;
};

/** Fecha local (no UTC) como YYYY-MM-DD. */
export const toLocalYMD = (d: Date = new Date()): string => {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${y}-${m}-${day}`;
};

export const firstDayOfMonthYMD = (d: Date = new Date()): string =>
  toLocalYMD(new Date(d.getFullYear(), d.getMonth(), 1));

/** Compara dos montos en centavos enteros. */
export const sameCents = (a: number, b: number): boolean =>
  Math.round((a || 0) * 100) === Math.round((b || 0) * 100);
