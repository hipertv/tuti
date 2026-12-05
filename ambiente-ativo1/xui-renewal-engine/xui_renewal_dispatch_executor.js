function check(condition, code) {

    if (!condition) {
        throw new Error(code)
    }

}

function executeDispatch(payload) {

    const path =
        "/opt/gestor-saas-multiagente/" +
        "domain-v1/xui-renewal-engine/" +
        "renewal_dispatch_bridge.py"

    const raw = JSON.stringify(payload)

    check(
        raw.length <= 8192,
        "REQUEST_TOO_LARGE"
    )

    const command = $os.cmd(
        "/usr/bin/python3",
        "-B",
        path
    )

    const input = command.stdinPipe()
    const output = command.stdoutPipe()

    let started = false
    let waited = false

    try {

        command.start()

        started = true

        try {

            input.write(
                toBytes(raw)
            )

        } finally {

            input.close()

        }

        let response = ""

        const buffer = new Uint8Array(1024)

        while (true) {

            let count

            try {

                count = output.read(buffer)

            } catch (error) {

                if (
                    String(error).includes("EOF")
                ) {

                    break

                }

                throw error

            }

            if (!count) {
                break
            }

            response += toString(
                buffer.slice(0, count)
            )

            check(
                response.length <= 8192,
                "RESPONSE_TOO_LARGE"
            )

        }

        command.wait()

        waited = true

        const result = JSON.parse(response)

        check(
            result &&
            typeof result === "object" &&
            typeof result.success === "boolean" &&
            typeof result.code === "string" &&
            /^[A-Z0-9_]{3,80}$/.test(result.code) &&
            [
                "not_sent",
                "unknown",
                "confirmed"
            ].includes(result.dispatchState) &&
            result.retryAllowed === false,
            "INVALID_EXECUTOR_RESPONSE"
        )

        return result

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

    executeDispatch

}
