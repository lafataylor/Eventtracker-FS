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
import { getCurrentUser, setUserDefaultCity } from '../../services/lib/user';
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
            <span className="text-beaming-orange text-lg font-medium lowercase">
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
        <h1 className="text-3xl font-bold text-beaming-orange mb-2">
          {language === 'es' ? 'Cuenta y ajustes' : 'Account & Settings'}
        </h1>
        <p className="text-sm text-stone-gray mb-8">
          {language === 'es'
            ? 'Elige la ciudad que se abre después de iniciar sesión.'
            : 'Choose the city that opens after you log in.'}
        </p>

        <section>
          <h2 className="text-lg font-semibold text-beaming-orange-light mb-3">
            {language === 'es' ? 'Ciudad predeterminada' : 'Default city'}
          </h2>
          <div className="flex flex-col gap-2">
            {servedCities.map((city) => {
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
                  className={`w-full text-left px-4 py-3 rounded-xl font-semibold ${
                    selected
                      ? 'bg-gunmetal-gray text-beaming-orange'
                      : 'bg-slate-black text-beaming-orange-light hover:bg-gunmetal-gray'
                  }`}
                >
                  {city.name}
                </button>
              );
            })}
            {/* None stays outside any city scroller so clearing a default
                is always visible (browser pass 2026-12-11). */}
            <button
              type="button"
              disabled={savingDefaultCity}
              onClick={() => {
                void saveDefaultCity(null);
              }}
              className={`w-full text-left px-4 py-3 rounded-xl font-semibold ${
                !defaultCitySlug
                  ? 'bg-gunmetal-gray text-beaming-orange'
                  : 'bg-slate-black text-stone-gray hover:bg-gunmetal-gray'
              }`}
            >
              {language === 'es' ? 'Ninguna' : 'None'}
            </button>
          </div>
        </section>
      </main>
    </div>
  );
};

export default AccountSettings;
