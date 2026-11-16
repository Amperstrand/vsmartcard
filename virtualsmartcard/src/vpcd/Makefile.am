libvpcd_la_SOURCES = vpcd.c lock.c
libvpcd_la_LDFLAGS = -no-undefined $(PTHREAD_LIBS)
libvpcd_la_CPPFLAGS = $(PTHREAD_CFLAGS)

noinst_HEADERS = vpcd.h lock.h

noinst_LTLIBRARIES = libvpcd.la

if WIN32

libvpcd_la_LDFLAGS += -lws2_32

endif
