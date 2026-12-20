import axiosClient from '../apiClient';
import Cookies from 'js-cookie';
import {
  GetEventByIDRequest,
  GetEventByUserRequest,
  GetEventByDateRequest,
  GetEventByDateRangeRequest,
  GetEventByFilterRequest,
  GetEventsBySearchTermRequest,
  AddFeedbackRequest,
  AddFavoriteEventRequest,
  RemoveFavoriteEventRequest,
} from '../../interface/eventInterface';

// Favorites used to travel with only an email. 2026-12-19: the API now
// names the user from this login token and ignores any email the browser
// still sends. Admin EventCreate may hold adminToken instead of userToken.
function favoritesAuthHeaders() {
  if (typeof window === 'undefined') return {};
  const token = Cookies.get('userToken') || Cookies.get('adminToken');
  return token ? { Authorization: 'Token ' + token } : {};
}

function getEvent(params: GetEventByIDRequest) {
  return axiosClient.get(`event/`, { params: params });
}

function getEventByUser(params: GetEventByUserRequest) {
  return axiosClient.get(`event/user/`, { params: params });
}

function getEventByDate(params: GetEventByDateRequest) {
  return axiosClient.get(`event/date/`, { params: params });
}

function getEventByDateRange(params: GetEventByDateRangeRequest) {
  return axiosClient.get(`event/date/range/`, { params: params });
}

function getEventByFilter(data: GetEventByFilterRequest) {
  return axiosClient.post(`event/filter/`, data);
}

function getEventsBySearchTerm(
  params: GetEventsBySearchTermRequest,
  config: object = {}
) {
  // config carries axios options (e.g. cancelToken). It must stay separate
  // from params: anything in params is serialized into the query string.
  return axiosClient.get('event/search/', { params: params, ...config });
}

function addFeedback(data: AddFeedbackRequest) {
  return axiosClient.post('event/feedback/', data);
}

function getFavoritedEvents() {
  return axiosClient.get('event/favorites/', {
    headers: favoritesAuthHeaders(),
  });
}

function getSharedFavoritedEvents(params: { email: string }) {
  // Share links still name the person by email. 2026-12-19: the caller
  // must be signed in; the email only chooses whose list to read.
  return axiosClient.get('event/favorites/shared/', {
    params: params,
    headers: favoritesAuthHeaders(),
  });
}

function addFavoriteEvent(data: AddFavoriteEventRequest) {
  return axiosClient.post('event/favorites/add/', data, {
    headers: favoritesAuthHeaders(),
  });
}

function removeFavoriteEvent(data: RemoveFavoriteEventRequest) {
  return axiosClient.post('event/favorites/remove/', data, {
    headers: favoritesAuthHeaders(),
  });
}

function getLocations() {
  return axiosClient.get('event/locations/');
}

export default {
  getEvent,
  getEventByUser,
  getEventByDate,
  getEventByDateRange,
  getEventByFilter,
  getEventsBySearchTerm,
  addFeedback,
  getFavoritedEvents,
  getSharedFavoritedEvents,
  addFavoriteEvent,
  removeFavoriteEvent,
  getLocations,
};
