'use client'

import React, { useEffect, useState } from 'react';
import { useRouter } from 'next/router';
import { logout } from '../../store/actions/auth';
import { useStore } from '../../store/store';
import GeneralFeedbackDialog from './GeneralFeedbackDialog';
import { FaBars } from 'react-icons/fa';
import { cityPath, citySlugFromPath, DEFAULT_CITY_NAME } from '../../utils/utils';
import {
  canonicalDefaultCitySlug,
  readUserDefaultCity,
  rememberUserDefaultCity,
  signedInLandingPath,
} from '../../utils/defaultCity';
import { fetchServedCities } from '../../utils/servedCities';
import { getCurrentUser, setUserDefaultCity } from '../../services/lib/user';

interface UserDropdownProps {
  isHomeSelected?: boolean; // Made optional
  isFavoritesSelected?: boolean; // Made optional
  isAboutSelected?: boolean; // Made optional
  language?: string;
  isLoggedOut?: boolean;
  setActiveDropdown?: (dropdown: string) => void;
  resetDropdowns?: boolean;
  hideDropdown?: boolean;
}

const UserDropdown: React.FC<UserDropdownProps> = ({ isHomeSelected = false, isFavoritesSelected = false, isAboutSelected = false, language = 'en', isLoggedOut = false, resetDropdowns = false, setActiveDropdown = () => {}, hideDropdown = false }) => {
  const [_, dispatch] = useStore();
  const [isOpen, setIsOpen] = useState(false);
  const router = useRouter();
  const [initials, setInitials] = useState('');
  const [userFirstName, setUserFirstName] = useState('');
  const [userLastName, setUserLastName] = useState('');
  const [isFeedbackDialogOpen, setIsFeedbackDialogOpen] = useState(false);
  const [servedCities, setServedCities] = useState<{ name: string; slug: string }[]>([]);
  const [defaultCitySlug, setDefaultCitySlug] = useState<string | null>(null);
  const [savingDefaultCity, setSavingDefaultCity] = useState(false);

  useEffect(() => {
    const userFirstName = localStorage.getItem('userFirstName') || '';
    const userLastName = localStorage.getItem('userLastName') || '';
    setUserFirstName(userFirstName);
    setUserLastName(userLastName);
    setInitials((userFirstName.charAt(0) || '') + (userLastName.charAt(0) || ''));
  }, []);

  const toggleDropdown = () => {
    setIsOpen(!isOpen);
    setActiveDropdown('user');
  };
  
  useEffect(() => {
    if (resetDropdowns) {
      setIsOpen(false);
    }
  }, [resetDropdowns]);

  useEffect(() => {
    if (!isOpen || isLoggedOut) return;
    setDefaultCitySlug(readUserDefaultCity());
    fetchServedCities().then((rows) => {
      const cleaned = rows
        .filter((row) => row.slug || row.name)
        .map((row) => ({ name: row.name, slug: row.slug || row.name }));
      setServedCities(
        cleaned.length
          ? cleaned
          : [
              { name: 'Mexico City', slug: 'mexicocity' },
              { name: 'Los Angeles', slug: 'losangeles' },
              { name: 'Berlin', slug: 'berlin' },
              { name: 'Bali', slug: 'bali' },
            ]
      );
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
  }, [isOpen, isLoggedOut]);

  const handleNavigation = (path: string) => { 
    const curPath = router.asPath.split('?')[0]; // Get the current path without query parameters

    // Remember the city page we left so Favorites/About back can restore it
    // instead of always dumping people on Mexico City (2026-12-04).
    if (path === '/about' || path === '/favorites') {
      try {
        const citySlug = citySlugFromPath(curPath);
        if (citySlug) {
          localStorage.setItem('lastCity', citySlug);
        }
      } catch (e) {
        // fail silently if localStorage is unavailable
      }
    }

    const newPath = language === 'es' ? `${path}/es/` : path + '/';

    if (curPath == newPath) {
      const currentQuery = { ...router.query };
      currentQuery.email = 'null';
      router.push({
        pathname: router.pathname,
        query: currentQuery,
      }).then(() => {
        router.reload();
      });
    } else {
      router.push(newPath); // Navigate to the new path
    }
    setIsOpen(false);
  };

  const handleLogout = () => {
    logout(false)(dispatch);
    if (language === 'es') {
      router.push('/login/es');
    } else {
      router.push('/login');
    }
  };

  const handleLanguageChange = (lang: string) => {
    if (lang === 'es') {
      localStorage.setItem('language', 'es');
      router.push(cityPath(DEFAULT_CITY_NAME, 'es'));
    } else {
      localStorage.setItem('language', 'en');
      router.push(cityPath(DEFAULT_CITY_NAME));
    }
  };

  const showGeneralFeedbackDialog = () => {
    setIsFeedbackDialogOpen(true);
  };

  const closeFeedbackDialog = () => {
    setIsFeedbackDialogOpen(false);
  };

  if (hideDropdown) {
    return null;
  }

  return (
    <div className="relative inline-block text-left">
      <div>
        {false && !isLoggedOut && <button
          onClick={toggleDropdown}
          className="ml-1 inline-flex justify-center items-center w-10 h-10 rounded-full border border-gray-300 shadow-sm bg-beaming-orange-dark text-sm font-semibold text-black hover:bg-gray-50 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-offset-gray-100 focus:ring-indigo-500"
        >
          {initials}
        </button>}
        {true && <button
            className="ml-[-5px] md:ml-[0px] flex items-center justify-center w-10 h-10 text-beaming-orange rounded-full"
            onClick={toggleDropdown}
          >
              <FaBars className="w-6 h-6" />
        </button>}
      </div>

      {isOpen && !isLoggedOut && (
        <div className="absolute right-0 z-10 mt-2 w-56 rounded-md shadow-lg bg-slate-black ring-1 ring-black ring-opacity-5 border border-2 border-midnight-transparent">
          <div className="py-1" role="menu" aria-orientation="vertical" aria-labelledby="options-menu">
            <div className="px-4 flex flex-col justify-between items-center pt-2 text-sm text-white">
              <span className="block py-2 text-sm  text-white text-left"> {userFirstName} {userLastName}</span>
            </div>
            <button
              onClick={() => {
                setIsOpen(false);
                router.push(
                  signedInLandingPath(
                    language === 'es' ? 'es' : 'en',
                    readUserDefaultCity()
                  )
                );
              }}
              className={`block w-full text-left px-4 py-2 mt-2 text-[16px] md:text-[16px] md:text-md font-semibold text-beaming-orange-light mx-3 w-[90%] text-center ${isHomeSelected ? 'bg-gunmetal-gray mx-2 rounded-lg border border-2 border-midnight-transparent' : ' hover:bg-gray-100'}`}
            >
              {language === 'es' ? 'Inicio' : 'Home'}
            </button>
            <button
              onClick={() => handleNavigation('/favorites')}
              className={`block w-full text-left px-4 py-2 text-[16px] md:text-[16px] md:text-md font-semibold text-beaming-orange-light mx-3 w-[90%] text-center ${isFavoritesSelected ? 'bg-gunmetal-gray mx-2 rounded-lg border border-2 border-midnight-transparent' : ' hover:bg-gray-100'}`}
            >
              {language === 'es' ? 'Favoritos' : 'Favorites'}
            </button>
            <button
              onClick={() => handleNavigation('/about')}
              className={`block w-full text-left px-4 py-2 text-[16px] md:text-[16px] md:text-md font-semibold text-beaming-orange-light mx-3 w-[90%] text-center hover:bg-gray-100 ${isAboutSelected ? 'bg-gunmetal-gray mx-2 rounded-lg border border-2 border-midnight-transparent' : ''}`}
            >
              {language === 'es' ? 'Acerca de' : 'About/FAQ'}
            </button>
            <div className="px-3 pt-2 pb-1">
              <p className="text-[12px] text-beaming-orange-light text-center mb-1">
                {language === 'es' ? 'Ciudad predeterminada' : 'Default city'}
              </p>
              <div className="flex flex-col gap-1 max-h-[140px] overflow-y-auto">
                {servedCities.map((city) => {
                  const slug = canonicalDefaultCitySlug(city.slug || city.name, servedCities);
                  const selected = slug && defaultCitySlug === slug;
                  return (
                    <button
                      key={slug || city.name}
                      type="button"
                      disabled={savingDefaultCity || !slug}
                      onClick={async () => {
                        if (!slug) return;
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
                      }}
                      className={`block w-full text-center px-2 py-1 text-[14px] font-semibold rounded-lg ${
                        selected
                          ? 'bg-gunmetal-gray text-beaming-orange'
                          : 'text-beaming-orange-light hover:bg-gray-100'
                      }`}
                    >
                      {city.name}
                    </button>
                  );
                })}
              </div>
              {/* None stays outside the city scroller so clearing a default
                  is always visible, even when extra served cities overflow
                  (browser pass 2026-12-11). */}
              <button
                type="button"
                disabled={savingDefaultCity}
                onClick={async () => {
                  setSavingDefaultCity(true);
                  try {
                    await setUserDefaultCity(null);
                    rememberUserDefaultCity(null);
                    setDefaultCitySlug(null);
                  } catch {
                    // Leave the previous choice if the save fails.
                  } finally {
                    setSavingDefaultCity(false);
                  }
                }}
                className={`block w-full text-center px-2 py-1 mt-1 text-[13px] font-semibold rounded-lg ${
                  !defaultCitySlug
                    ? 'bg-gunmetal-gray text-beaming-orange'
                    : 'text-stone-gray hover:bg-gray-100'
                }`}
              >
                {language === 'es' ? 'Ninguna' : 'None'}
              </button>
            </div>
            <button
              onClick={() => showGeneralFeedbackDialog()}
              className={`block w-full text-left px-4 py-2 text-[16px] md:text-[16px] md:text-md font-semibold text-beaming-orange-light mx-3 w-[90%] text-center ${false ? 'bg-gunmetal-gray mx-2 rounded-lg border border-2 border-midnight-transparent' : ' hover:bg-gray-100'}`}
            >
              {language === 'es' ? 'Enviar comentarios' : 'Submit Feedback'}
            </button>
            <button
              onClick={handleLogout}
              className="block w-full text-left px-4 py-2 mb-2 text-[16px] md:text-[16px] md:text-md text-muted-red hover:bg-gray-100 font-semibold text-center"
            >
              {language === 'es' ? 'Cerrar sesión' : 'Logout'}
            </button>
            <div className="px-4 flex flex-col justify-between items-center py-2 pb-4 text-sm text-white">
              {language != 'es' && <span className="text-xs text-white text-beaming-orange-light hover:cursor-pointer" onClick={() => handleLanguageChange('es')}>Switch to 🇲🇽 Español</span>}
              {language == 'es' && <span className="text-xs text-white text-beaming-orange-light hover:cursor-pointer" onClick={() => handleLanguageChange('en')}>Switch to 🇺🇸 English</span>}
            </div>
          </div>
        </div>
      )}

      {isOpen && isLoggedOut && (
        <div className="absolute right-0 z-10 mt-2 w-56 rounded-md shadow-lg bg-slate-black ring-1 ring-black ring-opacity-5 border border-2 border-midnight-transparent">
          <div className="py-1" role="menu" aria-orientation="vertical" aria-labelledby="options-menu">
            <div className="px-4 flex flex-col justify-between items-center py-2 pb-4 text-sm text-white">
              <button
                onClick={() => router.push(language === 'es' ? '/login/es' : '/login')}
                className="block w-full text-left px-4 pt-2 pb-1 text-[16px] md:text-[16px] md:text-md font-semibold text-beaming-orange-light mx-3 w-[90%] text-center hover:bg-gray-100 mb-4"
              >
                {language === 'es' ? 'Iniciar sesión o registrarse' : 'Login or Sign Up'}
              </button>
              
              <button
                onClick={() => handleNavigation('/about')}
                className={`block rounded-lg w-full text-left px-4  text-[14px] md:text-md font-semibold text-beaming-orange mx-3 w-[90%] text-center mb-5 ${isAboutSelected ? 'bg-gunmetal-gray mx-2 rounded-lg border border-2 border-midnight-transparent' : ''}`}
              >
                {language === 'es' ? 'Acerca de' : 'About/FAQ'}
              </button>

              {language != 'es' && <span className="text-xs text-white text-beaming-orange-light hover:cursor-pointer" onClick={() => handleLanguageChange('es')}>Switch to 🇲🇽 Español</span>}
              {language == 'es' && <span className="text-xs text-white text-beaming-orange-light hover:cursor-pointer" onClick={() => handleLanguageChange('en')}>Switch to 🇺🇸 English</span>}

            </div>
          </div>
        </div>
      )}

      {isFeedbackDialogOpen && (
        <GeneralFeedbackDialog onClose={closeFeedbackDialog} />
      )}
    </div>
    
  );
};

export default UserDropdown;
