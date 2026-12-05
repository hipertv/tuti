export interface RenewalResponse {

    success: boolean

    code: string

    requestId?: string

    clientId?: string

    planId?: string

    expiresAt?: number

    price?: number

    confirmationRegistered?: boolean

    expiresInSeconds?: number

    writeEnabled?: boolean

    synchronized?: boolean

    localSynchronizationRequired?: boolean

    dispatchState?: "not_sent" | "unknown" | "confirmed"

    retryAllowed?: boolean

}

export interface RenewalRequest {

    clientId: string

    planId: string

    requestId: string

}

export type RenewalTransport = (

    path: string,

    body: Record<string, unknown>

) => Promise<RenewalResponse>

export function createRenewalRequestId(): string {

    if (

        !globalThis.crypto ||

        typeof globalThis.crypto.getRandomValues !== "function"

    ) {

        throw new Error("SECURE_RANDOM_UNAVAILABLE")

    }

    const bytes = new Uint8Array(24)

    globalThis.crypto.getRandomValues(bytes)

    return "renew-" + Array.from(bytes)

        .map(value => value.toString(16).padStart(2, "0"))

        .join("")

}

function validateRequest(request: RenewalRequest): void {

    if (

        !/^[a-z0-9]{15}$/.test(request.clientId) ||

        !/^[a-z0-9]{15}$/.test(request.planId) ||

        !/^[A-Za-z0-9_-]{16,64}$/.test(request.requestId)

    ) {

        throw new Error("INVALID_RENEWAL_REQUEST")

    }

}

export async function confirmRenewal(

    transport: RenewalTransport,

    request: RenewalRequest

): Promise<RenewalResponse> {

    validateRequest(request)

    const result = await transport(

        "/backend/v1/xui/renewals",

        {

            action: "confirm",

            clientId: request.clientId,

            planId: request.planId,

            requestId: request.requestId,

            confirmation: "CONFIRM_RENEWAL"

        }

    )

    if (

        result.success !== true ||

        result.code !== "RENEWAL_CONFIRMATION_REGISTERED" ||

        result.requestId !== request.requestId ||

        result.clientId !== request.clientId ||

        result.planId !== request.planId ||

        result.confirmationRegistered !== true ||

        result.writeEnabled !== false ||

        result.dispatchState !== "not_sent"

    ) {

        throw new Error("RENEWAL_CONFIRMATION_FAILED")

    }

    return result

}

export async function dispatchRenewal(

    transport: RenewalTransport,

    request: RenewalRequest

): Promise<RenewalResponse> {

    validateRequest(request)

    try {

        const result = await transport(

            "/backend/v1/xui/renewals/dispatch",

            {

                clientId: request.clientId,

                planId: request.planId,

                requestId: request.requestId,

                confirmation: "CONFIRM_RENEWAL"

            }

        )

        if (

            result.code === "RENEWAL_POLICY_DISABLED" &&

            result.success === false &&

            result.dispatchState === "not_sent"

        ) {

            return {

                success: false,

                code: "RENEWAL_POLICY_DISABLED",

                requestId: request.requestId,

                dispatchState: "not_sent",

                retryAllowed: false

            }

        }

        if (

            result.success === true &&

            result.requestId === request.requestId &&

            result.clientId === request.clientId &&

            result.planId === request.planId &&

            Number.isSafeInteger(result.expiresAt) &&

            result.dispatchState === "confirmed" &&

            result.retryAllowed === false &&

            (

                (

                    result.code === "XUI_RENEWAL_SYNCHRONIZED" &&

                    result.synchronized === true

                ) ||

                (

                    result.code === "XUI_RENEWAL_CONFIRMED" &&

                    result.localSynchronizationRequired === true

                )

            )

        ) {

            return result

        }

    } catch (_) {

        // A communication failure does not prove
        // that the remote renewal was not performed.

    }

    return {

        success: false,

        code: "RENEWAL_RECONCILIATION_REQUIRED",

        requestId: request.requestId,

        dispatchState: "unknown",

        retryAllowed: false

    }

}

export async function recoverRenewal(

    transport: RenewalTransport,

    request: RenewalRequest

): Promise<RenewalResponse> {

    validateRequest(request)

    const result = await transport(

        "/backend/v1/xui/renewals/recover",

        {

            clientId: request.clientId,

            requestId: request.requestId

        }

    )

    if (

        result.success === true &&

        result.code === "XUI_RENEWAL_SYNCHRONIZED" &&

        result.requestId === request.requestId &&

        result.clientId === request.clientId &&

        result.planId === request.planId &&

        result.synchronized === true &&

        Number.isSafeInteger(result.expiresAt)

    ) {

        return result

    }

    return {

        success: false,

        code: "RENEWAL_SYNCHRONIZATION_PENDING",

        requestId: request.requestId,

        retryAllowed: false

    }

}


import pb from '@/lib/pocketbase/client'

export function renewalSessionOwner(): string {

    const owner = pb.authStore.record?.id

    if (!owner || !pb.authStore.isValid) {

        throw new Error(
            'Sua sessão expirou. Entre novamente.'
        )

    }

    return owner

}

export function createRenewalTransport(
    owner: string
): RenewalTransport {

    return async (path, body) => {

        if (renewalSessionOwner() !== owner) {

            throw new Error('SESSION_CHANGED')

        }

        try {

            const result = await pb.send<RenewalResponse>(
                path,
                {
                    method: 'POST',
                    body,
                    requestKey: null
                }
            )

            if (renewalSessionOwner() !== owner) {

                throw new Error('SESSION_CHANGED')

            }

            return result

        } catch (error) {

            if (renewalSessionOwner() !== owner) {

                throw new Error('SESSION_CHANGED')

            }

            const failure = error as {

                status?: number

                response?: RenewalResponse

            }

            if (

                failure.status === 409 &&

                failure.response?.success === false &&

                failure.response.code ===
                    'RENEWAL_POLICY_DISABLED' &&

                failure.response.dispatchState ===
                    'not_sent' &&

                failure.response.retryAllowed === false

            ) {

                return failure.response

            }

            throw error

        }

    }

}

