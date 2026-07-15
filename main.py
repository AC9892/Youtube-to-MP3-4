import multiprocessing

from app.gui import YouTubeToMP3App


if __name__ == "__main__":
    multiprocessing.freeze_support()
    app = YouTubeToMP3App()
    app.mainloop()
