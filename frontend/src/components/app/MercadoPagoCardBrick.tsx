"use client";

import React, { useEffect, useId, useRef, useState } from "react";
import { Loader2, ShieldCheck } from "lucide-react";

export interface CardBrickSubmission {
  card_token: string;
  payment_method_id?: string;
  issuer_id?: string | number;
  installments: number;
  payer_email?: string;
  payer_doc_type?: string;
  payer_doc_number?: string;
}

interface MercadoPagoCardBrickProps {
  publicKey: string;
  amount: number;
  payerEmail: string;
  submitLabel?: string;
  onSubmitToken: (data: CardBrickSubmission) => Promise<void>;
  onError?: (message: string) => void;
}

interface BrickController {
  unmount: () => Promise<void> | void;
}

interface MpBrickFormData {
  token?: string;
  payment_method_id?: string;
  issuer_id?: string | number;
  installments?: number;
  payer?: {
    email?: string;
    identification?: {
      type?: string;
      number?: string;
    };
  };
}

declare global {
  interface Window {
    MercadoPago?: new (
      publicKey: string,
      options?: { locale?: string }
    ) => {
      bricks: () => {
        create: (
          brickType: string,
          containerId: string,
          settings: Record<string, unknown>
        ) => Promise<BrickController>;
      };
    };
  }
}

const MP_SDK_SRC = "https://sdk.mercadopago.com/js/v2";

function loadMercadoPagoSdk(): Promise<void> {
  if (typeof window === "undefined") return Promise.resolve();
  if (window.MercadoPago) return Promise.resolve();

  const existing = document.querySelector<HTMLScriptElement>(`script[src="${MP_SDK_SRC}"]`);
  if (existing) {
    return new Promise((resolve, reject) => {
      if (window.MercadoPago) {
        resolve();
        return;
      }
      existing.addEventListener("load", () => resolve(), { once: true });
      existing.addEventListener(
        "error",
        () => reject(new Error("Falha ao carregar o SDK do Mercado Pago.")),
        { once: true }
      );
    });
  }

  return new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = MP_SDK_SRC;
    script.async = true;
    script.onload = () => resolve();
    script.onerror = () => reject(new Error("Não foi possível carregar o SDK do Mercado Pago."));
    document.head.appendChild(script);
  });
}

export function MercadoPagoCardBrick({
  publicKey,
  amount,
  payerEmail,
  submitLabel = "Pagar com Cartão",
  onSubmitToken,
  onError,
}: MercadoPagoCardBrickProps) {
  const rawId = useId();
  const containerId = `mp-card-brick-${rawId.replace(/[^a-zA-Z0-9_-]/g, "")}`;
  const [ready, setReady] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);

  const onSubmitRef = useRef(onSubmitToken);
  const onErrorRef = useRef(onError);
  useEffect(() => {
    onSubmitRef.current = onSubmitToken;
    onErrorRef.current = onError;
  }, [onSubmitToken, onError]);

  useEffect(() => {
    let cancelled = false;
    let controller: BrickController | null = null;

    async function mountBrick() {
      setReady(false);
      setLoadError(null);

      try {
        await loadMercadoPagoSdk();
        if (cancelled || !window.MercadoPago) return;

        const container = document.getElementById(containerId);
        if (container) {
          container.innerHTML = "";
        }

        const mp = new window.MercadoPago(publicKey, { locale: "pt-BR" });
        const bricksBuilder = mp.bricks();

        controller = await bricksBuilder.create("cardPayment", containerId, {
          initialization: {
            amount: Number(amount.toFixed(2)),
            payer: {
              email: payerEmail,
            },
          },
          customization: {
            visual: {
              style: {
                theme: "dark",
                customVariables: {
                  formBackgroundColor: "#0D1117",
                  baseColor: "#238636",
                  baseColorFirstVariant: "#2EA043",
                  baseColorSecondVariant: "#3FB950",
                  textPrimaryColor: "#F0F6FC",
                  textSecondaryColor: "#8B949E",
                  inputBackgroundColor: "#010409",
                  borderRadiusSmall: "8px",
                  borderRadiusMedium: "10px",
                  borderRadiusLarge: "12px",
                  outlinePrimaryColor: "#3FB950",
                  errorColor: "#F85149",
                  successColor: "#3FB950",
                },
              },
              texts: {
                formSubmit: submitLabel,
              },
            },
            paymentMethods: {
              maxInstallments: 1,
            },
          },
          callbacks: {
            onReady: () => {
              if (!cancelled) setReady(true);
            },
            onSubmit: async (formData: MpBrickFormData) => {
              if (!formData?.token) {
                onErrorRef.current?.("O Mercado Pago não retornou um token de cartão válido.");
                return;
              }
              await onSubmitRef.current({
                card_token: formData.token,
                payment_method_id: formData.payment_method_id,
                issuer_id: formData.issuer_id,
                installments: Number(formData.installments || 1),
                payer_email: formData.payer?.email || payerEmail,
                payer_doc_type: formData.payer?.identification?.type,
                payer_doc_number: formData.payer?.identification?.number,
              });
            },
            onError: (err: unknown) => {
              const msg =
                err && typeof err === "object" && "message" in err
                  ? String((err as { message?: unknown }).message)
                  : "Erro ao inicializar o checkout de cartão Mercado Pago.";
              if (!cancelled) {
                setLoadError(msg);
                onErrorRef.current?.(msg);
              }
            },
          },
        });
      } catch (err) {
        const msg =
          err instanceof Error
            ? err.message
            : "Não foi possível carregar o componente oficial do Mercado Pago.";
        if (!cancelled) {
          setLoadError(msg);
          onErrorRef.current?.(msg);
        }
      }
    }

    if (amount > 0 && publicKey) {
      mountBrick();
    }

    return () => {
      cancelled = true;
      if (controller && typeof controller.unmount === "function") {
        try {
          void controller.unmount();
        } catch {
          // ignore cleanup errors on unmount
        }
      }
    };
  }, [publicKey, amount, payerEmail, submitLabel, containerId]);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
      <div
        style={{
          display: "flex",
          alignItems: "center",
          gap: 8,
          fontSize: 12.5,
          color: "var(--ink-secondary)",
        }}
      >
        <ShieldCheck size={15} color="#3FB950" />
        <span>
          Os dados do cartão são criptografados diretamente pelo{" "}
          <strong style={{ color: "var(--ink-primary)" }}>Mercado Pago</strong> e nunca passam pelo
          servidor da Bclean.
        </span>
      </div>

      {!ready && !loadError ? (
        <div
          style={{
            display: "flex",
            alignItems: "center",
            gap: 8,
            padding: 16,
            borderRadius: 10,
            border: "1px solid var(--border-hairline)",
            backgroundColor: "var(--bg-canvas)",
            fontSize: 13,
            color: "var(--ink-muted)",
          }}
        >
          <Loader2 size={15} className="spin" />
          Carregando formulário seguro Mercado Pago...
        </div>
      ) : null}

      {loadError ? (
        <div className="alert alert--crimson" style={{ margin: 0 }}>
          <span>{loadError}</span>
        </div>
      ) : null}

      <div id={containerId} />
    </div>
  );
}
