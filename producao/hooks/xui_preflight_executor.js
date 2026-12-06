const EXECUTOR =
  '/opt/gestor-saas-multiagente/' +
  'domain-v1/xui-engine/xui_gateway_adapter.py'

function executeRequest(payload) {

  const command = $os.cmd(
    '/usr/bin/python3',
    '-B',
    EXECUTOR
  )

  const input = command.stdinPipe()
  const output = command.stdoutPipe()

  const serialized = JSON.stringify(payload)

  const bytes = toBytes(serialized)

  if (bytes.length > 16384) {
    input.close()
    output.close()
    throw new Error('REQUEST_TOO_LARGE')
  }

  let started = false
  let waited = false

  try {

    command.start()

    started = true

    try {

      input.write(bytes)

    } finally {

      input.close()

    }

    let result = ''

    const buffer = new Uint8Array(1024)

    while (true) {

      let count

      try {

        count = output.read(buffer)

      } catch (error) {

        if (
          String(error).includes('EOF')
        ) {
          break
        }

        throw error

      }

      if (!count) break

      result += toString(
        buffer.slice(0, count)
      )

      if (result.length > 2097152) {
        throw new Error(
          'EXECUTOR_RESPONSE_TOO_LARGE'
        )
      }

    }

    command.wait()

    waited = true

    const response = JSON.parse(result)

    if (
      !response ||
      typeof response.success !== 'boolean' ||
      typeof response.code !== 'string'
    ) {

      throw new Error(
        'INVALID_EXECUTOR_RESPONSE'
      )

    }

    return response

  } finally {

    try {
      input.close()
    } catch (_) {}

    try {
      output.close()
    } catch (_) {}

    if (started && !waited) {

      try {
        command.wait()
      } catch (_) {}

    }

  }

}

module.exports = {
  executeRequest
}
