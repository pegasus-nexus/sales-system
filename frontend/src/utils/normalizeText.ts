/** Para buscar sin distinguir mayúsculas ni tildes. */
export const normalizeText = (text: string) => text.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();
