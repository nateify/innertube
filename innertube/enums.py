from enum import StrEnum


class Endpoint(StrEnum):
    CONFIG = "config"
    GUIDE = "guide"
    PLAYER = "player"
    BROWSE = "browse"
    SEARCH = "search"
    NEXT = "next"
    VISITOR_ID = "visitor_id"
    GET_TRANSCRIPT = "get_transcript"
    MUSIC_GET_SEARCH_SUGGESTIONS = "music/get_search_suggestions"
    MUSIC_GET_QUEUE = "music/get_queue"


class Request(StrEnum):
    CONFIG = "Config"
    SEARCH = "Search"
    PLAYER = "Player"
    HOME = "Home"
    CHANNEL_PAGE = "ChannelPage"
    PLAYLIST = "Playlist"
    WATCH_NEXT = "WatchNext"
    BROWSE_HOME_PAGE = "BrowseHomePage"
    BROWSE_ARTIST_DETAIL_PAGE = "BrowseArtistDetailPage"
    BROWSE_ALBUM_DETAIL_PAGE = "BrowseAlbumDetailPage"
    BROWSE_PLAYLIST_DETAIL_PAGE = "BrowsePlaylistDetailPage"
    BROWSE_EXPLORE_PAGE = "BrowseExplorePage"
    BROWSE_NEW_RELEASES_PAGE = "BrowseNewReleasesPage"
    BROWSE_CHARTS_PAGE = "BrowseChartsPage"
    BROWSE_MOODS_AND_GENRES_PAGE = "BrowseMoodsAndGenresPage"
    BROWSE_MOODS_AND_GENRES_CATEGORY_PAGE = "BrowseMoodsAndGenresCategoryPage"
    MUSIC_GUIDE = "MusicGuide"
    MUSIC_QUEUE = "MusicQueue"
    MUSIC_WATCH_NEXT = "MusicWatchNext"
    MUSIC_SEARCH_SUGGESTIONS = "MusicSearchSuggestions"
    MOBILE_MAIN_APP_GUIDE = "MobileMainAppGuide"
    WEB_MAIN_APP_GUIDE = "WebMainAppGuide"


class ErrorStatus(StrEnum):
    FAILED_PRECONDITION = "FAILED_PRECONDITION"


class RequestContext(StrEnum):
    CHANNEL_CREATOR = "channel_creator"


class BrowseId(StrEnum):
    MUSIC_EXPLORE = "FEmusic_explore"
    MUSIC_NEW_RELEASES = "FEmusic_new_releases"
    MUSIC_CHARTS = "FEmusic_charts"
    MUSIC_HOME = "FEmusic_home"
    MUSIC_MOODS_AND_GENRES = "FEmusic_moods_and_genres"
    MUSIC_MOODS_AND_GENRES_CATEGORY = "FEmusic_moods_and_genres_category"
    WHAT_TO_WATCH = "FEwhat_to_watch"
    SHORTS = "FEshorts"
    LIBRARY = "FElibrary"
    KIDS_HOME = "FEkids_home"
