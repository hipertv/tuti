/** Commercial cents and CSV helpers, no remote calls. */
export function numeric(raw: string, money = false): number | null {
  const m = (money ? /^(\d{1,16})(?:[,.](\d{1,2}))?$/ : /^(\d{1,16})$/).exec(raw.trim());
  if (!m) return null;
  const n = Number(money ? m[1] + (m[2] || '').padEnd(2,'0') : m[1]);
  return Number.isSafeInteger(n) ? n : null;
}
export const centsText = (n: number) => { const s=String(n).padStart(3,'0');return s.slice(0,-2)+','+s.slice(-2); };
export const csvCell = (v: unknown) => {const s=String(v??'');return '"'+(/^[\s\uFEFF]*[=+@-]|^[\t\r\n]/u.test(s)?"'"+s:s).replace(/"/g,'""')+'"';};
export const csv = (rows: unknown[][]) => '\uFEFF'+rows.map(r=>r.map(csvCell).join(';')).join('\r\n')+'\r\n';
export const ranges = [['base','Valor base',true],['extra','Valor extra',true],['rec','Dias de recorrência',false],['conn','Mínimo de conexões',false],['clients','Máximo de clientes',false],['reload','Créditos de recarga',false]] as const;
export function monthlyFilters(raw: Record<string,string>): Record<string,string|number> {
  const out:Record<string,string|number>={monthly:raw.monthly??'yes',page:1};
  for(const key of ['q','status','role','mode','due_from','due_to','created_from','created_to'])if(raw[key]?.trim())out[key]=raw[key].trim();
  for(const [key,label,money] of ranges){for(const suffix of ['_min','_max']){const v=raw[key+suffix]?.trim();if(!v)continue;const n=numeric(v,money);if(n===null)throw Error(label+': valor inválido.');out[key+suffix]=n;}const a=out[key+'_min'],b=out[key+'_max'];if(typeof a==='number'&&typeof b==='number'&&a>b)throw Error(label+': intervalo invertido.');}
  return out;
}
