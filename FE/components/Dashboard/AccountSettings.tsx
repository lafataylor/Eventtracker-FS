import React, { useEffect, useState } from 'react';
import { useRouter } from 'next/router';
import Head from 'next/head';
import Image from 'next/image';
import UserDropdown from './UserDropdown';
import {
  cityPath,
  displayLocationName,
  toLocationSlug,
} from '../../utils/utils';
import {
  canonicalDefaultCitySlug,
  readUserDefaultCity,
  rememberUserDefaultCity,
} from '../../utils/defaultCity';
import { fetchServedCities } from '../../utils/servedCities';
import {
  getCurrentUser,
  setUserDefaultCity,
  setUserUsername,
} from '../../services/lib/user';
import { useStore } from '../../store/store';

type AccountSettingsProps = {
  language: 'en' | 'es';
};

const FALLBACK_CITIES = [
  { name: 'Mexico City', slug: 'mexicocity' },
  { name: 'Los Angeles', slug: 'losangeles' },
  { name: 'Berlin', slug: 'berlin' },
  { name: 'Bali', slug: 'bali' },
];

const AccountSettings: React.FC<AccountSettingsProps> = ({ language }) => {
  const router = useRouter();
  const [state] = useStore();
  const { auth } = state;
  const [mounted, setMounted] = useState(false);
  const [activeDropdown, setActiveDropdown] = useState('');
  const [citySlug, setCitySlug] = useState(toLocationSlug('Mexico City'));
  const [servedCities, setServedCities] = useState<{ name: string; slug: string }[]>([]);
  const [defaultCitySlug, setDefaultCitySlug] = useState<string | null>(null);
  const [savingDefaultCity, setSavingDefaultCity] = useState(false);
  const [username, setUsername] = useState('');
  const [savingUsername, setSavingUsername] = useState(false);

  useEffect(() => {
    setMounted(true);
    try {
      const storedCity = localStorage.getItem('lastCity');
      if (storedCity) {
        setCitySlug(toLocationSlug(storedCity));
      }
    } catch {
      // ignore if localStorage is unavailable
    }
  }, []);

  useEffect(() => {
    if (!mounted || !auth.isUserLoggedIn) return;
    setDefaultCitySlug(readUserDefaultCity());
    fetchServedCities().then((rows) => {
      const cleaned = rows
        .filter((row) => row.slug || row.name)
        .map((row) => ({ name: row.name, slug: row.slug || row.name }));
      setServedCities(cleaned.length ? cleaned : FALLBACK_CITIES);
    });
    getCurrentUser()
      .then((res) => {
        const slug = res.data?.user?.defaultCity || null;
        rememberUserDefaultCity(slug);
        setDefaultCitySlug(slug);
        setUsername(res.data?.user?.username || '');
      })
      .catch(() => {
        // Keep the last login copy if /auth/me is unreachable.
      });
  }, [mounted, auth.isUserLoggedIn]);

  const formattedCityName = displayLocationName(citySlug);
  const exitPath = cityPath(citySlug, language);

  const saveDefaultCity = async (slug: string | null) => {
    setSavingDefaultCity(true);
    try {
      await setUserDefaultCity(slug);
      rememberUserDefaultCity(slug);
      setDefaultCitySlug(slug);
    } catch {
      // Leave the previous choice if the save fails.
    } finally {
      setSavingDefaultCity(false);
    }
  };

  const saveUsername = async () => {
    setSavingUsername(true);
    try {
      const next = username.trim();
      await setUserUsername(next || null);
      setUsername(next);
    } catch {
      // Leave the typed value if the save fails.
    } finally {
      setSavingUsername(false);
    }
  };

  const rowClass = (selected: boolean, muted = false) =>
    `flex w-full items-center justify-between px-5 py-4 text-left ${
      selected
        ? 'bg-[#302621] font-semibold text-beaming-orange'
        : muted
          ? 'font-normal text-stone-gray'
          : 'font-normal text-mist-white'
    }`;

  const Indicator = ({ selected }: { selected: boolean }) =>
    selected ? (
      <span className="flex h-7 w-7 items-center justify-center rounded-full bg-beaming-orange text-sm font-bold text-midnight">
        ✓
      </span>
    ) : (
      <span className="h-7 w-7 rounded-full border border-stone-gray" />
    );

  return (
    <div className="py-5 font-montserrat min-h-screen bg-midnight">
      <Head>
        <title>
          {language === 'es'
            ? "Cuenta y ajustes - Lafa's List"
            : "Account & Settings - Lafa's List"}
        </title>
      </Head>

      <nav className="fixed top-0 left-0 w-[100vw] flex flex-row items-center justify-between px-4 py-4 lg:px-10 border-0 z-10 bg-midnight">
        <div className="flex items-center gap-3">
          <img
            src="/images/leftChevron.svg"
            className="mr-1 w-8 h-8 text-beaming-orange-light brightness-[1.3] hover:text-beaming-orange hover:cursor-pointer"
            onClick={() => router.push(exitPath)}
            alt=""
          />
          <div className="flex items-end gap-3">
            <div className="w-[125px] overflow-hidden">
              <Image
                src="/images/wordMark.png"
                alt="Lafa's List"
                width={240}
                height={80}
                onClick={() => router.push(exitPath)}
                className="cursor-pointer max-w-none"
              />
            </div>
            <span className="text-beaming-orange text-lg font-medium">
              {formattedCityName}
            </span>
          </div>
        </div>

        <div className="flex items-center gap-2">
          {mounted && auth.isUserLoggedIn && (
            <UserDropdown
              setActiveDropdown={setActiveDropdown}
              resetDropdowns={activeDropdown !== 'user'}
              language={language}
            />
          )}
        </div>
      </nav>

      <main className="px-6 pt-24 pb-12 max-w-[640px] mx-auto text-mist-white">
        <h1 className="text-4xl font-bold text-beaming-orange mb-8">
          {language === 'es' ? 'Cuenta y ajustes' : 'Account & Settings'}
        </h1>

        <section className="mb-10">
          <label className="block text-lg font-semibold text-mist-white mb-2" htmlFor="account-username">
            {language === 'es' ? 'Nombre de usuario' : 'Username'}
          </label>
          <input
            id="account-username"
            type="text"
            value={username}
            disabled={savingUsername}
            onChange={(event) => setUsername(event.target.value)}
            onBlur={() => {
              void saveUsername();
            }}
            className="w-full rounded-2xl border border-[#3a3936] bg-[#22201e] px-4 py-3 text-mist-white outline-none focus:border-beaming-orange"
            autoComplete="username"
          />
        </section>

        <section>
          <h2 className="text-2xl font-bold text-mist-white mb-2">
            {language === 'es' ? 'Ciudad predeterminada' : 'Default city'}
          </h2>
          <p className="text-base text-stone-gray mb-5">
            {language === 'es'
              ? 'Elige la ciudad que se abre después de iniciar sesión.'
              : 'Choose the city that opens after you log in.'}
          </p>
          <div className="overflow-hidden rounded-[24px] border border-[#3a3936] bg-[#22201e]">
            {servedCities.map((city, index) => {
              const slug = canonicalDefaultCitySlug(
                city.slug || city.name,
                servedCities
              );
              const selected = Boolean(slug && defaultCitySlug === slug);
              return (
                <button
                  key={slug || city.name}
                  type="button"
                  disabled={savingDefaultCity || !slug}
                  onClick={() => {
                    if (!slug) return;
                    void saveDefaultCity(slug);
                  }}
                  className={`${rowClass(selected)} ${
                    index > 0 ? 'border-t border-[#353230]' : ''
                  }`}
                >
                  <span>{city.name}</span>
                  <Indicator selected={selected} />
                </button>
              );
            })}
            {/* None stays last so clearing a default is always visible. */}
            <button
              type="button"
              disabled={savingDefaultCity}
              onClick={() => {
                void saveDefaultCity(null);
              }}
              className={`${rowClass(!defaultCitySlug, true)} border-t border-[#353230]`}
            >
              <span>{language === 'es' ? 'Ninguna' : 'None'}</span>
              <Indicator selected={!defaultCitySlug} />
            </button>
          </div>
          <p className="mt-4 text-sm text-stone-gray">
            ✓{' '}
            {language === 'es'
              ? 'Preferencias guardadas automáticamente'
              : 'Preferences saved automatically'}
          </p>
        </section>
      </main>
    </div>
  );
};

export default AccountSettings;
