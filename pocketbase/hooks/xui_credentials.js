// pocketbase/hooks/xui_credentials.js — Frente 2 (0.0.21): criptografia de
// credenciais de servidores XUI (api_key, master_password).
//
// Exigência do dono: "Não armazene API Key, Access Code ou senhas em texto
// plano". Valores são cifrados com $security.encrypt — AES-256-GCM nativo do
// PocketBase (o MESMO mecanismo da migração 0014) — com a secret XUI_CRED_KEY
// (32 caracteres, lida via $os.getenv). Formato gravado:
// "enc:v1:<texto-cifrado>".
//
// A credencial é decifrada SOMENTE na memória, no momento do uso
// (serverCredential, em xui_sync_lib.js) — nenhum endpoint a devolve ao
// frontend; os campos são ocultados na resposta dos endpoints de listagem.
//
// Idempotente: texto sem o prefixo enc:v1: é cifra; valor já cifrado é
// devolvido como está; sem XUI_CRED_KEY, encrypt devolve '' (o chamador
// não grava em claro) e decrypt devolve '' (mensagem "aguardando credencial").

var CRED_PREFIX = 'enc:v1:'

/** Chave AES de 32 chars a partir da secret XUI_CRED_KEY; null se ausente. */
function credKey() {
  var raw = String($os.getenv('XUI_CRED_KEY') || '').trim()
  if (!raw) return null
  if (raw.length < 32) {
    console.warn('xui_credentials: XUI_CRED_KEY deve ter 32 caracteres')
    return null
  }
  return raw.slice(0, 32)
}

/** Cifra texto plano → "enc:v1:<cifrado>" (AES-256-GCM, mesmo formato da 0014). */
function encryptCredential(plain) {
  var value = String(plain === undefined || plain === null ? '' : plain)
  if (!value || value.indexOf(CRED_PREFIX) === 0) return value
  var key = credKey()
  if (!key) {
    // Sem secret: não grava em claro — o hook responde "aguardando credencial".
    console.warn('xui_credentials: XUI_CRED_KEY ausente — credencial não armazenada')
    return ''
  }
  try {
    return CRED_PREFIX + $security.encrypt(value, key)
  } catch (err) {
    console.error('xui_credentials: falha ao cifrar credencial — ' + err)
    return ''
  }
}

/** Decifra "enc:v1:..." → texto plano SOMENTE na memória. Idempotente: texto
 *  sem o prefixo é devolvido como está (dado legado ainda não cifrado). */
function decryptCredential(stored) {
  var value = String(stored === undefined || stored === null ? '' : stored)
  if (!value || value.indexOf(CRED_PREFIX) !== 0) return value
  var key = credKey()
  if (!key) {
    console.warn('xui_credentials: XUI_CRED_KEY ausente — não é possível decifrar')
    return ''
  }
  try {
    return String($security.decrypt(value.slice(CRED_PREFIX.length), key))
  } catch (err) {
    console.error('xui_credentials: falha ao decifrar credencial — ' + err)
    return ''
  }
}

/** true quando o valor já está no formato cifrado desta lib. */
function isEncryptedCredential(stored) {
  return String(stored || '').indexOf(CRED_PREFIX) === 0
}

module.exports = {
  encryptCredential: encryptCredential,
  decryptCredential: decryptCredential,
  isEncryptedCredential: isEncryptedCredential,
  CRED_PREFIX: CRED_PREFIX,
}
