// 0014 — Frente 2 (0.0.21): criptografia de credenciais de servidores XUI.
// Exigência do dono: "Não armazene API Key, Access Code ou senhas em texto
// plano". api_key e master_password em xui_servers passam a guardar AES-256-GCM
// via $security.encrypt (nativo do PocketBase, disponível EM MIGRAÇÕES e em
// pb_hooks — não usa __hooks, CryptoJS nem Web Crypto). Formato gravado:
// "enc:v1:<texto-cifrado-base64>".
//
// A chave é a secret XUI_CRED_KEY (exatamente 32 caracteres — requisito do
// $security.*). Lida com $os.getenv, global disponível em migrações.
//
// Idempotente: re-processa somente registros cujo valor NÃO tem o prefixo
// "enc:v1:" (nunca decifra nem re-cifra o que já está cifrado). Nenhum
// registro é apagado; se o secret não estiver disponível, a migração PULA os
// registros sem erro fatal (reprocessados numa execução futura).
/// <reference path="../types.d.ts" />

var CRED_PREFIX = 'enc:v1:'

/** Chave AES de 32 chars a partir da secret XUI_CRED_KEY; null se ausente. */
function credKeyInline() {
  var raw = String($os.getenv('XUI_CRED_KEY') || '').trim()
  if (!raw) return null
  if (raw.length < 32) {
    console.warn('0014: XUI_CRED_KEY deve ter 32 caracteres — migração pula sem erro')
    return null
  }
  return raw.slice(0, 32)
}

migrate(
  (app) => {
    var key = credKeyInline()
    if (!key) return
    let records
    try {
      records = app.findRecordsByFilter('xui_servers', 'id != ""', '', 0, 0)
    } catch (_) {
      return // coleção ainda não existe — nada a fazer
    }
    let encryptedCount = 0
    records.forEach((rec) => {
      let touched = false
      ;['api_key', 'master_password'].forEach((field) => {
        const plain = rec.getString(field)
        if (!plain || plain.indexOf(CRED_PREFIX) === 0) return
        try {
          rec.set(field, CRED_PREFIX + $security.encrypt(plain, key))
          touched = true
        } catch (err) {
          // Não corrompe o registro: mantém o valor como está e segue.
          console.error('0014: falha ao cifrar ' + field + ' — ' + err)
        }
      })
      if (touched) {
        app.save(rec)
        encryptedCount++
      }
    })
    console.log('0014: ' + encryptedCount + ' servidor(es) com credenciais cifradas')
  },
  (app) => {
    // Down: decifra de volta para texto plano (reversão consciente; a exigência
    // de não-texto-plano vale para cima, não para baixo).
    var key = credKeyInline()
    if (!key) return
    let records
    try {
      records = app.findRecordsByFilter('xui_servers', 'id != ""', '', 0, 0)
    } catch (_) {
      return
    }
    records.forEach((rec) => {
      let touched = false
      ;['api_key', 'master_password'].forEach((field) => {
        const stored = rec.getString(field)
        if (!stored || stored.indexOf(CRED_PREFIX) !== 0) return
        try {
          rec.set(field, $security.decrypt(stored.slice(CRED_PREFIX.length), key))
          touched = true
        } catch (err) {
          console.error('0014 down: falha ao decifrar credencial — ' + err)
        }
      })
      if (touched) app.save(rec)
    })
  },
)
