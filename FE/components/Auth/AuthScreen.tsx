import React, { useState } from 'react';
import Image from 'next/image';
import { useRouter } from 'next/router';
import { HiOutlineEye, HiOutlineEyeSlash, HiOutlineGlobeAlt } from 'react-icons/hi2';
import { IoArrowBack } from 'react-icons/io5';
import LoadingDialog from '../overlay/LoadingDialog';
import InfoOverlay from '../Admin/InfoOverlay';
import { login, register } from '../../store/actions/auth';
import { useStore } from '../../store/store';
import { HIDE_INFO_OVERLAY } from '../../store/actions/type';
import { cityPath, DEFAULT_CITY_NAME } from '../../utils/utils';
import {
  AUTH_RETURN_STORAGE_KEY,
  AuthLanguage,
  authBackDestination,
  authCopy,
  destinationLanguageLabel,
  signupPayload,
  validateSignup,
} from '../../utils/authScreens';

type AuthMode = 'login' | 'signup';

const fieldClass =
  'w-full min-h-[48px] rounded-xl border border-[#413F3E] bg-[#252322] px-4 py-3.5 text-base text-off-white placeholder:text-[#A09C99] outline-none focus:border-stone-gray';

export default function AuthScreen({
  mode,
  language,
}: {
  mode: AuthMode;
  language: AuthLanguage;
}) {
  const copy = authCopy[language];
  const router = useRouter();
  const [state, dispatch] = useStore();
  const { loader, auth } = state;
  const { overlay } = auth;
  const [showPassword, setShowPassword] = useState(false);

  const [loginForm, setLoginForm] = useState({ email: '', password: '' });
  const [registerForm, setRegisterForm] = useState({
    email: '',
    password: '',
    first_name: '',
    last_name: '',
    description: '',
  });
  const [errorMessages, setErrorMessages] = useState<{
    email?: string;
    password?: string;
    first_name?: string;
  }>({});

  const homePath = cityPath(DEFAULT_CITY_NAME, language === 'es' ? 'es' : undefined);
  const loginPath = language === 'es' ? '/login/es' : '/login';
  const registerPath = language === 'es' ? '/register/es' : '/register';

  const goBack = () => {
    let stored: string | null = null;
    try {
      stored = sessionStorage.getItem(AUTH_RETURN_STORAGE_KEY);
      sessionStorage.removeItem(AUTH_RETURN_STORAGE_KEY);
    } catch {
      stored = null;
    }
    router.push(authBackDestination(stored, language));
  };

  const switchLanguage = () => {
    const next = language === 'es' ? 'en' : 'es';
    try {
      localStorage.setItem('language', next);
    } catch {
      // Language still switches for this visit if storage is blocked.
    }
    if (mode === 'signup') {
      router.push(next === 'es' ? '/register/es' : '/register');
    } else {
      router.push(next === 'es' ? '/login/es' : '/login');
    }
  };

  const onLoginHandler = (e: React.FormEvent) => {
    e.preventDefault();
    if (loginForm.email !== '' && loginForm.password !== '') {
      login(
        {
          email: loginForm.email,
          password: loginForm.password,
        },
        false,
        language
      )(dispatch);
    }
  };

  const onRegisterHandler = (e: React.FormEvent) => {
    e.preventDefault();
    const errors = validateSignup(registerForm, language);
    setErrorMessages(errors);
    if (Object.keys(errors).length > 0) return;

    register(signupPayload(registerForm), false)(dispatch);
    router.push(loginPath);
  };

  return (
    <div className="flex min-h-screen flex-col bg-midnight px-5 pb-8 pt-5 font-montserrat">
      <header className="relative mx-auto flex w-full max-w-md items-center justify-center py-1">
        <button
          type="button"
          onClick={goBack}
          aria-label={copy.backAria}
          className="absolute left-0 flex h-11 w-11 items-center justify-center text-off-white"
        >
          <IoArrowBack className="h-6 w-6" />
        </button>
        <button
          type="button"
          onClick={() => router.push(homePath)}
          className="flex items-center"
          aria-label="Lafa's List"
        >
          <Image src="/images/wordMark.png" alt="Lafa's List" width={168} height={56} />
        </button>
      </header>

      <div className="mx-auto mt-10 flex w-full max-w-md flex-1 flex-col">
        <h1 className="text-left text-[28px] font-semibold leading-tight text-off-white">
          {mode === 'signup' ? copy.signupTitle : copy.loginTitle}
        </h1>
        <p className="mt-2 text-left text-base text-[#C4C0BC]">
          {mode === 'signup' ? copy.signupIntro : copy.loginIntro}
        </p>

        {mode === 'signup' ? (
          <form className="mt-8 flex flex-col gap-4" onSubmit={onRegisterHandler} noValidate>
            <div>
              <input
                type="text"
                placeholder={copy.firstName}
                autoComplete="given-name"
                className={fieldClass}
                value={registerForm.first_name}
                onChange={(e) =>
                  setRegisterForm({ ...registerForm, first_name: e.target.value })
                }
              />
              {errorMessages.first_name && (
                <p className="mt-1.5 text-sm text-vibrant-red">{errorMessages.first_name}</p>
              )}
            </div>
            <div>
              <input
                type="text"
                placeholder={copy.lastName}
                autoComplete="family-name"
                className={fieldClass}
                value={registerForm.last_name}
                onChange={(e) =>
                  setRegisterForm({ ...registerForm, last_name: e.target.value })
                }
              />
            </div>
            <div>
              <input
                type="email"
                placeholder={copy.email}
                autoComplete="email"
                className={fieldClass}
                value={registerForm.email}
                onChange={(e) =>
                  setRegisterForm({ ...registerForm, email: e.target.value })
                }
              />
              {errorMessages.email && (
                <p className="mt-1.5 text-sm text-vibrant-red">{errorMessages.email}</p>
              )}
            </div>
            <div className="relative">
              <input
                type={showPassword ? 'text' : 'password'}
                placeholder={copy.password}
                autoComplete="new-password"
                className={`${fieldClass} pr-12`}
                value={registerForm.password}
                onChange={(e) =>
                  setRegisterForm({ ...registerForm, password: e.target.value })
                }
              />
              <button
                type="button"
                onClick={() => setShowPassword(!showPassword)}
                aria-label={copy.togglePassword}
                className="absolute right-1 top-1/2 flex h-11 w-11 -translate-y-1/2 items-center justify-center text-[#C4C0BC]"
              >
                {showPassword ? (
                  <HiOutlineEyeSlash className="h-5 w-5" />
                ) : (
                  <HiOutlineEye className="h-5 w-5" />
                )}
              </button>
              {errorMessages.password && (
                <p className="mt-1.5 text-sm text-vibrant-red">{errorMessages.password}</p>
              )}
            </div>

            <button
              type="submit"
              className="mt-2 min-h-[48px] w-full rounded-xl bg-beaming-orange py-3.5 text-base font-semibold text-[#282726] transition md:hover:bg-beaming-orange-dark"
            >
              {copy.signupButton}
            </button>
          </form>
        ) : (
          <form className="mt-8 flex flex-col gap-4" onSubmit={onLoginHandler}>
            <input
              type="email"
              placeholder={copy.email}
              autoComplete="email"
              className={fieldClass}
              value={loginForm.email}
              onChange={(e) => setLoginForm({ ...loginForm, email: e.target.value })}
            />
            <div className="relative">
              <input
                type={showPassword ? 'text' : 'password'}
                placeholder={copy.password}
                autoComplete="current-password"
                className={`${fieldClass} pr-12`}
                value={loginForm.password}
                onChange={(e) => setLoginForm({ ...loginForm, password: e.target.value })}
              />
              <button
                type="button"
                onClick={() => setShowPassword(!showPassword)}
                aria-label={copy.togglePassword}
                className="absolute right-1 top-1/2 flex h-11 w-11 -translate-y-1/2 items-center justify-center text-[#C4C0BC]"
              >
                {showPassword ? (
                  <HiOutlineEyeSlash className="h-5 w-5" />
                ) : (
                  <HiOutlineEye className="h-5 w-5" />
                )}
              </button>
            </div>

            <button
              type="submit"
              className="mt-2 min-h-[48px] w-full rounded-xl bg-beaming-orange py-3.5 text-base font-semibold text-[#282726] transition md:hover:bg-beaming-orange-dark"
            >
              {copy.loginButton}
            </button>
          </form>
        )}

        <p className="mt-6 text-center text-sm text-[#C4C0BC]">
          {mode === 'signup' ? (
            <>
              {copy.alreadyHaveAccount}{' '}
              <a href={loginPath} className="font-medium text-beaming-orange">
                {copy.logInLink}
              </a>
            </>
          ) : (
            <>
              {copy.newHere}{' '}
              <a href={registerPath} className="font-medium text-beaming-orange">
                {copy.signUpLink}
              </a>
            </>
          )}
        </p>

        <div className="mt-auto flex justify-center pt-10">
          <button
            type="button"
            onClick={switchLanguage}
            className="flex min-h-[44px] items-center gap-2 px-3 text-[15px] text-off-white"
          >
            <HiOutlineGlobeAlt className="h-5 w-5 shrink-0 text-off-white" />
            {destinationLanguageLabel(language)}
          </button>
        </div>
      </div>

      {loader.isVisible && <LoadingDialog />}
      {overlay.isVisible && (
        <InfoOverlay
          message={overlay.message}
          onClose={() => dispatch({ type: HIDE_INFO_OVERLAY })}
          language={language}
        />
      )}
    </div>
  );
}
