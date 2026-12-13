// Copy and signup checks for the public login / register screens.
// 2026-12-13: the owner screenshot asked for “Create an account” / “Sign up”,
// left-aligned intro text, and no confirm-password field. The register API
// never took a second password (c_auth.user_register reads email + password
// only), so the form can drop confirmation without changing the payload.

export type AuthLanguage = 'en' | 'es';

export type AuthCopy = {
  backAria: string;
  loginTitle: string;
  loginIntro: string;
  loginButton: string;
  signupTitle: string;
  signupIntro: string;
  signupButton: string;
  email: string;
  password: string;
  firstName: string;
  lastName: string;
  alreadyHaveAccount: string;
  logInLink: string;
  newHere: string;
  signUpLink: string;
  togglePassword: string;
};

export const authCopy: Record<AuthLanguage, AuthCopy> = {
  en: {
    backAria: 'Back',
    loginTitle: 'Log in',
    loginIntro: 'See tonight’s events and your favorites.',
    loginButton: 'Log in',
    signupTitle: 'Create an account',
    signupIntro: 'Discover events and save your favorites.',
    signupButton: 'Sign up',
    email: 'Email',
    password: 'Password',
    firstName: 'First name',
    lastName: 'Last name',
    alreadyHaveAccount: 'Already have an account?',
    logInLink: 'Log in',
    newHere: 'New here?',
    signUpLink: 'Sign up',
    togglePassword: 'Toggle password visibility',
  },
  es: {
    backAria: 'Volver',
    loginTitle: 'Inicia sesión',
    loginIntro: 'Mira los eventos de esta noche y tus favoritos.',
    loginButton: 'Iniciar sesión',
    signupTitle: 'Crea una cuenta',
    signupIntro: 'Descubre eventos y guarda tus favoritos.',
    signupButton: 'Registrarse',
    email: 'Correo electrónico',
    password: 'Contraseña',
    firstName: 'Nombre',
    lastName: 'Apellido',
    alreadyHaveAccount: '¿Ya tienes una cuenta?',
    logInLink: 'Inicia sesión',
    newHere: '¿Eres nuevo?',
    signUpLink: 'Regístrate',
    togglePassword: 'Alternar visibilidad de la contraseña',
  },
};

export function destinationLanguageLabel(language: AuthLanguage): 'Español' | 'English' {
  return language === 'es' ? 'English' : 'Español';
}

function isSpanishPublicPath(path?: string): boolean {
  const bare = (path || '').split('?')[0];
  return (
    bare === '/es' ||
    bare.startsWith('/es/') ||
    bare === '/favorites/es' ||
    bare.startsWith('/favorites/es/') ||
    bare === '/about/es' ||
    bare.startsWith('/about/es/') ||
    bare === '/account/es' ||
    bare.startsWith('/account/es/')
  );
}

// 2026-12-13: signed-out hearts on Spanish city pages opened English /login.
export function publicLoginPath(
  language?: string | null,
  pagePath?: string
): '/login' | '/login/es' {
  if (language === 'es' || isSpanishPublicPath(pagePath)) return '/login/es';
  return '/login';
}

export type SignupFields = {
  email: string;
  password: string;
  first_name: string;
  last_name: string;
  description?: string;
};

export type SignupErrors = {
  email?: string;
  password?: string;
  first_name?: string;
};

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export function validateSignup(fields: SignupFields, language: AuthLanguage): SignupErrors {
  const errors: SignupErrors = {};
  const copy =
    language === 'es'
      ? {
          email: 'Por favor, ingresa una dirección de correo electrónico válida.',
          password: 'La contraseña debe tener al menos 6 caracteres.',
          first_name: 'El nombre es obligatorio.',
        }
      : {
          email: 'Please enter a valid email address.',
          password: 'Password must be at least 6 characters long.',
          first_name: 'First Name is required.',
        };

  if (!fields.email || !EMAIL_RE.test(fields.email)) {
    errors.email = copy.email;
  }
  if (!fields.password || fields.password.length < 6) {
    errors.password = copy.password;
  }
  if (!fields.first_name) {
    errors.first_name = copy.first_name;
  }
  return errors;
}

// 2026-12-13: a signed-out heart tap opens /login. The back arrow must
// return to that city page, not only when login was opened from the menu.
export const AUTH_RETURN_STORAGE_KEY = 'authReturnTo';

export function isAuthScreenPath(path: string): boolean {
  const bare = (path || '').split('?')[0].replace(/\/+$/, '') || '/';
  return (
    bare === '/login' ||
    bare === '/login/es' ||
    bare === '/register' ||
    bare === '/register/es'
  );
}

function isSafeInternalPath(path: string): boolean {
  if (!path || path[0] !== '/') return false;
  if (path.startsWith('//')) return false;
  if (path.includes('://')) return false;
  return !isAuthScreenPath(path);
}

export function rememberAuthReturnPath(
  fromPath: string,
  toPath: string
): string | null {
  if (!isAuthScreenPath(toPath)) return null;
  if (isAuthScreenPath(fromPath)) return null;
  if (!isSafeInternalPath(fromPath)) return null;
  return fromPath;
}

export function authBackDestination(
  stored: string | null | undefined,
  language: AuthLanguage
): string {
  if (stored && isSafeInternalPath(stored)) return stored;
  return language === 'es' ? '/es/mexicocity/' : '/mexicocity/';
}

export function signupPayload(fields: SignupFields) {
  return {
    email: fields.email,
    password: fields.password,
    first_name: fields.first_name,
    last_name: fields.last_name,
    description: fields.description || '',
  };
}
