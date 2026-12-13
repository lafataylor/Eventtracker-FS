'use client'

import React, { useEffect, useState } from 'react';
import { useRouter } from 'next/router';
import { logout } from '../../store/actions/auth';
import { useStore } from '../../store/store';
import GeneralFeedbackDialog from './GeneralFeedbackDialog';
import { FaBars, FaChevronRight } from 'react-icons/fa';
import {
  HiOutlineChatBubbleLeft,
  HiOutlineGlobeAlt,
  HiOutlineHeart,
  HiOutlineHome,
  HiOutlineInformationCircle,
} from 'react-icons/hi2';
import { FiLogIn, FiLogOut } from 'react-icons/fi';
import { cityPath, citySlugFromPath, DEFAULT_CITY_NAME } from '../../utils/utils';
import {
  readUserDefaultCity,
  signedInLandingPath,
} from '../../utils/defaultCity';
import {
  accountMenuInitials,
  accountMenuName,
  cleanAccountLabel,
} from '../../utils/accountLabel';
import { getCurrentUser } from '../../services/lib/user';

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
  const [userUsername, setUserUsername] = useState('');
  const [isFeedbackDialogOpen, setIsFeedbackDialogOpen] = useState(false);

  const applyAccountLabels = (
    username?: string | null,
    firstName?: string | null,
    lastName?: string | null
  ) => {
    const nextFirst = cleanAccountLabel(firstName);
    const nextLast = cleanAccountLabel(lastName);
    const nextUsername = cleanAccountLabel(username);
    setUserFirstName(nextFirst);
    setUserLastName(nextLast);
    setUserUsername(nextUsername);
    setInitials(accountMenuInitials(nextUsername, nextFirst, nextLast));
  };

  useEffect(() => {
    applyAccountLabels(
      localStorage.getItem('userUsername'),
      localStorage.getItem('userFirstName'),
      localStorage.getItem('userLastName')
    );
    if (isLoggedOut) return;
    getCurrentUser()
      .then((res) => {
        const user = res.data?.user || {};
        applyAccountLabels(user.username, user.firstName, user.lastName);
        try {
          localStorage.setItem('userUsername', cleanAccountLabel(user.username));
          localStorage.setItem('userFirstName', cleanAccountLabel(user.firstName));
          localStorage.setItem('userLastName', cleanAccountLabel(user.lastName));
        } catch {
          // Labels still show for this visit if storage is blocked.
        }
      })
      .catch(() => {
        // Keep the login copy if /auth/me is unreachable.
      });
  }, [isLoggedOut]);

  const toggleDropdown = () => {
    setIsOpen(!isOpen);
    setActiveDropdown('user');
  };
  
  useEffect(() => {
    if (resetDropdowns) {
      setIsOpen(false);
    }
  }, [resetDropdowns]);

  const rememberCityBeforeLeaving = () => {
    // Remember the city page we left so Favorites/About/Account back can
    // restore it instead of always dumping people on Mexico City (2026-12-04).
    try {
      const citySlug = citySlugFromPath(router.asPath.split('?')[0]);
      if (citySlug) {
        localStorage.setItem('lastCity', citySlug);
      }
    } catch (e) {
      // fail silently if localStorage is unavailable
    }
  };

  const handleNavigation = (path: string) => { 
    const curPath = router.asPath.split('?')[0]; // Get the current path without query parameters

    if (path === '/about' || path === '/favorites' || path === '/account') {
      rememberCityBeforeLeaving();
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

  const menuRowClass = (selected: boolean) =>
    `flex w-full items-center gap-3 rounded-xl px-3 py-3.5 text-left text-[17px] ${
      selected
        ? 'bg-gunmetal-gray font-semibold text-beaming-orange'
        : 'font-normal text-white hover:bg-gunmetal-gray'
    }`;

  // 2026-12-13: public logged-out menu restyle. Same destinations; rows
  // stay 44px so they remain easy to tap after the extra padding came off.
  const loggedOutRowClass =
    'flex min-h-[44px] w-full items-center gap-2.5 rounded-lg px-3 py-2 text-left text-[15px] hover:bg-white/5';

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
            className={`ml-[-5px] md:ml-[0px] flex items-center justify-center w-10 h-10 rounded-lg text-beaming-orange ${
              isOpen ? 'bg-white/10' : ''
            }`}
            onClick={toggleDropdown}
            aria-expanded={isOpen}
          >
              <FaBars className="w-6 h-6" />
        </button>}
      </div>

      {isOpen && !isLoggedOut && (
        <div className="absolute right-0 z-10 mt-3 w-[min(335px,72vw)] rounded-[20px] bg-[#303030] shadow-[0_10px_28px_rgba(0,0,0,0.38)]">
          <div className="px-2 pb-2 pt-1" role="menu" aria-orientation="vertical" aria-labelledby="options-menu">
            <div className="flex items-center gap-4 px-3 pb-3 pt-4">
              <div className="flex h-[62px] w-[62px] shrink-0 items-center justify-center rounded-full bg-gradient-to-b from-beaming-orange-light to-beaming-orange text-xl font-bold uppercase text-white">
                {initials}
              </div>
              <div className="min-w-0">
                <div className="truncate text-[19px] font-bold text-white">
                  {accountMenuName(userUsername, userFirstName, userLastName)}
                </div>
                <a
                  href={language === 'es' ? '/account/es/' : '/account/'}
                  onClick={(event) => {
                    event.stopPropagation();
                    rememberCityBeforeLeaving();
                    setIsOpen(false);
                  }}
                  className="mt-1 flex items-center gap-1 text-[14px] text-stone-gray hover:text-white"
                >
                  {language === 'es' ? 'Cuenta y ajustes' : 'Account & Settings'}
                  <FaChevronRight className="h-3 w-3 text-white" />
                </a>
              </div>
            </div>
            <div className="mx-3 border-t border-[#3a3936]" />
            <div className="px-1 pt-2">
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
                className={menuRowClass(isHomeSelected)}
              >
                <HiOutlineHome className={`h-6 w-6 ${isHomeSelected ? 'text-beaming-orange' : 'text-white'}`} />
                {language === 'es' ? 'Inicio' : 'Home'}
              </button>
              <a
                href={language === 'es' ? '/favorites/es/' : '/favorites/'}
                onClick={(event) => {
                  event.stopPropagation();
                  rememberCityBeforeLeaving();
                  setIsOpen(false);
                }}
                className={menuRowClass(isFavoritesSelected)}
              >
                <HiOutlineHeart className={`h-6 w-6 ${isFavoritesSelected ? 'text-beaming-orange' : 'text-white'}`} />
                {language === 'es' ? 'Favoritos' : 'Favorites'}
              </a>
              <a
                href={language === 'es' ? '/about/es/' : '/about/'}
                onClick={(event) => {
                  event.stopPropagation();
                  rememberCityBeforeLeaving();
                  setIsOpen(false);
                }}
                className={menuRowClass(isAboutSelected)}
              >
                <HiOutlineInformationCircle className={`h-6 w-6 ${isAboutSelected ? 'text-beaming-orange' : 'text-off-white'}`} />
                <span className={isAboutSelected ? '' : 'text-off-white'}>
                  {language === 'es' ? 'Acerca de' : 'About / FAQ'}
                </span>
              </a>
            </div>
            <div className="mx-3 my-1 border-t border-[#3a3936]" />
            <div className="px-1">
              <button
                onClick={() => showGeneralFeedbackDialog()}
                className={menuRowClass(false)}
              >
                <HiOutlineChatBubbleLeft className="h-6 w-6 text-white" />
                {language === 'es' ? 'Enviar comentarios' : 'Submit Feedback'}
              </button>
            </div>
            <div className="mx-3 my-1 border-t border-[#3a3936]" />
            <div className="px-1">
              <button
                onClick={handleLogout}
                className="flex w-full items-center gap-3 rounded-xl px-3 py-3 text-left text-[16px] font-semibold text-muted-red hover:bg-gunmetal-gray"
              >
                <FiLogOut className="h-6 w-6" />
                {language === 'es' ? 'Cerrar sesión' : 'Logout'}
              </button>
            </div>
            <div className="mx-3 my-1 border-t border-[#3a3936]" />
            <div className="px-1">
              <button
                type="button"
                onClick={() => handleLanguageChange(language === 'es' ? 'en' : 'es')}
                className="flex w-full items-center gap-3 rounded-xl px-3 py-3 text-left text-[15px] text-off-white hover:bg-gunmetal-gray"
              >
                <HiOutlineGlobeAlt className="h-6 w-6 text-off-white" />
                {language === 'es' ? 'English' : 'Español'}
              </button>
            </div>
          </div>
        </div>
      )}

      {isOpen && isLoggedOut && (
        <div className="absolute right-0 z-10 mt-2 w-[min(18.5rem,88vw)] rounded-xl bg-[#303030] shadow-[0_10px_28px_rgba(0,0,0,0.38)]">
          <div className="px-1.5 py-1.5" role="menu" aria-orientation="vertical" aria-labelledby="options-menu">
            <div className="flex flex-col items-start">
              <button
                onClick={() => router.push(language === 'es' ? '/login/es' : '/login')}
                className={`${loggedOutRowClass} min-h-[44px] whitespace-nowrap font-semibold text-beaming-orange`}
              >
                <FiLogIn className="h-5 w-5 shrink-0 text-beaming-orange" />
                {language === 'es' ? 'Iniciar sesión o registrarse' : 'Login or Sign Up'}
              </button>
              <div className="mx-2 my-0.5 w-[calc(100%-1rem)] border-t border-white/10" />
              <button
                onClick={() => handleNavigation('/about')}
                className={`${loggedOutRowClass} min-h-[44px] font-normal text-off-white ${
                  isAboutSelected ? 'bg-white/5' : ''
                }`}
              >
                <HiOutlineInformationCircle className="h-5 w-5 shrink-0 text-off-white" />
                {language === 'es' ? 'Acerca de' : 'About / FAQ'}
              </button>
              <button
                type="button"
                onClick={() => handleLanguageChange(language === 'es' ? 'en' : 'es')}
                className={`${loggedOutRowClass} min-h-[44px] font-normal text-off-white`}
              >
                <HiOutlineGlobeAlt className="h-5 w-5 shrink-0 text-off-white" />
                {language === 'es' ? 'English' : 'Español'}
              </button>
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
