import { zodResolver } from "@hookform/resolvers/zod";
import { ShieldCheck } from "lucide-react";
import { useState, type ReactNode } from "react";
import { useForm } from "react-hook-form";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router-dom";
import { z } from "zod";
import { Alert, Button, Card, CardContent, Field, Input } from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { useAuth } from "@/lib/auth";

function AuthLayout({ title, subtitle, children }: { title: string; subtitle?: string; children: ReactNode }) {
  return (
    <div className="flex min-h-full items-center justify-center px-4 py-12">
      <div className="w-full max-w-sm">
        <div className="mb-6 flex flex-col items-center text-center">
          <div className="mb-3 grid size-11 place-items-center rounded-lg bg-primary text-primary-foreground"><ShieldCheck className="size-5" /></div>
          <h1 className="text-xl font-semibold">{title}</h1>
          {subtitle && <p className="mt-1 text-sm text-muted-foreground">{subtitle}</p>}
        </div>
        <Card><CardContent className="py-6">{children}</CardContent></Card>
        <p className="mt-6 text-center text-xs text-muted-foreground">
          The Operations Hub never asks for internet-banking passwords, PINs or OTPs.
        </p>
      </div>
    </div>
  );
}

export const loginSchema = z.object({
  email: z.email("Enter a valid email address"),
  password: z.string().min(1, "Enter your password"),
});

export function LoginPage() {
  const { login, status } = useAuth();
  const nav = useNavigate();
  const [error, setError] = useState<string | null>(null);
  const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm<z.infer<typeof loginSchema>>({
    resolver: zodResolver(loginSchema),
  });
  if (status === "signed_in") return <Navigate to="/" replace />;
  return (
    <AuthLayout title="SACCO AI Operations Hub" subtitle="Sign in to continue">
      <form className="space-y-4" noValidate onSubmit={handleSubmit(async (v) => {
        setError(null);
        try { await login(v.email, v.password); nav("/", { replace: true }); }
        catch (e) { setError(e instanceof ApiError ? e.message : "Sign-in failed"); }
      })}>
        {error && <Alert tone="danger">{error}</Alert>}
        <Field label="Email" htmlFor="email" error={errors.email?.message}>
          <Input id="email" type="email" autoComplete="username" aria-invalid={!!errors.email} {...register("email")} />
        </Field>
        <Field label="Password" htmlFor="password" error={errors.password?.message}>
          <Input id="password" type="password" autoComplete="current-password" aria-invalid={!!errors.password} {...register("password")} />
        </Field>
        <Button type="submit" className="w-full" loading={isSubmitting}>Sign in</Button>
        <div className="text-center"><Link to="/forgot-password" className="text-sm text-primary hover:underline">Forgot password?</Link></div>
      </form>
    </AuthLayout>
  );
}

export function ForgotPasswordPage() {
  const [sent, setSent] = useState(false);
  const schema = z.object({ email: z.email("Enter a valid email address") });
  const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm<z.infer<typeof schema>>({ resolver: zodResolver(schema) });
  return (
    <AuthLayout title="Reset your password" subtitle="We will email you a reset link">
      {sent ? (
        <div className="space-y-4">
          <Alert tone="success">If an account exists for that email, a reset link has been sent. The link expires in 30 minutes.</Alert>
          <Link to="/login" className="block text-center text-sm text-primary hover:underline">Back to sign in</Link>
        </div>
      ) : (
        <form className="space-y-4" noValidate onSubmit={handleSubmit(async (v) => {
          await api.post("/api/v1/auth/password-reset/request", v).catch(() => undefined);
          setSent(true);
        })}>
          <Field label="Email" htmlFor="email" error={errors.email?.message}>
            <Input id="email" type="email" aria-invalid={!!errors.email} {...register("email")} />
          </Field>
          <Button type="submit" className="w-full" loading={isSubmitting}>Send reset link</Button>
          <Link to="/login" className="block text-center text-sm text-primary hover:underline">Back to sign in</Link>
        </form>
      )}
    </AuthLayout>
  );
}

export const newPasswordSchema = z.object({
  new_password: z.string().min(10, "At least 10 characters").regex(/[A-Za-z]/, "Include a letter").regex(/\d/, "Include a digit"),
  confirm: z.string(),
}).refine((v) => v.new_password === v.confirm, { path: ["confirm"], message: "Passwords do not match" });

export function ResetPasswordPage() {
  const [params] = useSearchParams();
  // The link carries the token after "#", which browsers never send to the server (so it cannot end up in
  // web server logs). Older links used "?token=" and still work.
  const token = new URLSearchParams(window.location.hash.replace(/^#/, "")).get("token") ?? params.get("token") ?? "";
  const [done, setDone] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm<z.infer<typeof newPasswordSchema>>({ resolver: zodResolver(newPasswordSchema) });
  return (
    <AuthLayout title="Choose a new password">
      {done ? (
        <div className="space-y-4">
          <Alert tone="success">Password updated. All other sessions were signed out.</Alert>
          <Link to="/login" className="block text-center text-sm text-primary hover:underline">Sign in</Link>
        </div>
      ) : !token ? <Alert tone="danger">This reset link is missing its token.</Alert> : (
        <form className="space-y-4" noValidate onSubmit={handleSubmit(async (v) => {
          setError(null);
          try { await api.post("/api/v1/auth/password-reset/confirm", { token, new_password: v.new_password }); setDone(true); }
          catch (e) { setError(e instanceof ApiError ? e.message : "Reset failed"); }
        })}>
          {error && <Alert tone="danger">{error}</Alert>}
          <Field label="New password" htmlFor="np" error={errors.new_password?.message} hint="At least 10 characters with a letter and a digit">
            <Input id="np" type="password" autoComplete="new-password" {...register("new_password")} />
          </Field>
          <Field label="Confirm password" htmlFor="cp" error={errors.confirm?.message}>
            <Input id="cp" type="password" autoComplete="new-password" {...register("confirm")} />
          </Field>
          <Button type="submit" className="w-full" loading={isSubmitting}>Update password</Button>
        </form>
      )}
    </AuthLayout>
  );
}
