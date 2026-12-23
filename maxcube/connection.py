import collections
import socket
import logging
import time

logger = logging.getLogger(__name__)


class Traffic(object):
    """Every line to and from the Cube of the last few minutes, for the plugin's web page.
    Entries: (number, wall clock time, direction, text); direction ">" to the Cube, "<" from it,
    "*" for events such as connecting."""
    KEEP_SECONDS = 5 * 60
    MAX_ENTRIES = 5000

    def __init__(self):
        self.entries = collections.deque()
        self.seq = 0

    def add(self, direction, text):
        now = time.time()
        for line in text.replace('\r', '').split('\n'):
            if line.strip():
                self.seq += 1
                self.entries.append((self.seq, now, direction, line.strip()))
        self.trim(now)

    def trim(self, now=None):
        now = time.time() if now is None else now
        while self.entries and (now - self.entries[0][1] > self.KEEP_SECONDS or len(self.entries) > self.MAX_ENTRIES):
            self.entries.popleft()

    def since(self, seq):
        self.trim()
        return [e for e in self.entries if e[0] > seq]


traffic = Traffic()


class LoggedSocket(object):
    """A socket that writes what goes through it to `traffic`, line by line."""

    def __init__(self, sock):
        self._sock = sock
        self._partial = b''

    def __getattr__(self, name):
        return getattr(self._sock, name)

    def connect(self, address):
        traffic.add('*', 'connecting to %s:%s' % address)
        try:
            self._sock.connect(address)
        except Exception as e:
            traffic.add('*', 'could not connect: ' + str(e))
            raise
        traffic.add('*', 'connected')

    def send(self, data):
        count = self._sock.send(data)
        traffic.add('>', data[:count].decode('utf-8', 'replace'))
        return count

    def sendall(self, data):
        self._sock.sendall(data)
        traffic.add('>', data.decode('utf-8', 'replace'))

    def recv(self, size):
        data = self._sock.recv(size)
        if not data:
            self._flush()
            traffic.add('*', 'the Cube closed the connection')
            return data
        self._partial += data
        if b'\n' in self._partial:
            complete, self._partial = self._partial.rsplit(b'\n', 1)
            traffic.add('<', complete.decode('utf-8', 'replace'))
        return data

    def _flush(self):
        if self._partial:
            traffic.add('<', self._partial.decode('utf-8', 'replace'))
            self._partial = b''

    def close(self):
        self._flush()
        traffic.add('*', 'connection closed')
        self._sock.close()


class MaxCubeConnection(object):
    def __init__(self, host, port):
        self.host = host
        self.port = port
        self.socket = None
        self.response = None

    def connect(self):
        logger.debug('Connecting to Max! Cube at ' + self.host + ':' + str(self.port))
        try:
            if self.socket:
                self.disconnect()
        except Exception as e:
            logger.debug('Tried disconnecting from cube, caught Exception: ' + str(e))

        try:
            self.socket = LoggedSocket(socket.socket(socket.AF_INET, socket.SOCK_STREAM))
            self.socket.settimeout(5)  # Increased timeout for better reliability
            self.socket.connect((self.host, self.port))
            logger.debug('Successfully connected to MAX! Cube')
            self.read()
        except socket.timeout:
            logger.error('Connection timeout to MAX! Cube at ' + self.host + ':' + str(self.port))
            raise
        except socket.error as e:
            logger.error('Socket error connecting to MAX! Cube: ' + str(e))
            raise
        except Exception as e:
            logger.error('Unexpected error connecting to MAX! Cube: ' + str(e))
            raise

    def read(self):
        buffer_size = 4096
        buffer = bytearray([])
        more = True

        while more:
            try:
                tmp = self.socket.recv(buffer_size)
                more = len(tmp) > 0
                buffer += tmp
            except socket.timeout:
                break
        self.response = buffer.decode('utf-8')

    def send(self, command):
        self.socket.send(command.encode('utf-8'))
        self.read()

    def disconnect(self):
        if self.socket:
            self.send('q:\r\n')
            self.socket.close()
        self.socket = None


class MaxCubePermanentConnection(MaxCubeConnection):
    """Keeps one connection open and asks for new data over it.

    The Cube only sends its configuration when a connection is opened, so that
    part is remembered. A lost connection is opened again at the next request.
    """
    TIMEOUT = 10

    def __init__(self, host, port):
        super(MaxCubePermanentConnection, self).__init__(host, port)
        self.buffer = b''
        self.config = ''
        self.times_opened = 0

    def connect(self):
        if self.socket:
            try:
                self.discard_input()
                self.response = self.config + self.request('l:\r\n')
                return
            except Exception as e:
                logger.debug('Connection to Cube was lost, opening a new one: ' + str(e))
                self.close()
        try:
            self.buffer = b''
            self.socket = LoggedSocket(socket.socket(socket.AF_INET, socket.SOCK_STREAM))
            self.socket.settimeout(self.TIMEOUT)
            self.socket.connect((self.host, self.port))
            self.response = self.read_until('L:')
        except Exception:
            self.close()
            raise
        self.config = self.response[:self.response.rindex('L:')]
        self.times_opened += 1

    def discard_input(self):
        # Drop data the Cube sent by itself, so that old data is not taken for the answer
        self.buffer = b''
        self.socket.setblocking(False)
        try:
            while True:
                if not self.socket.recv(4096):
                    raise ConnectionError('connection closed by Cube')
        except BlockingIOError:
            pass
        finally:
            self.socket.settimeout(self.TIMEOUT)

    def read_until(self, prefix):
        deadline = time.monotonic() + self.TIMEOUT
        text = ''
        while time.monotonic() < deadline:
            while b'\n' in self.buffer:
                line, self.buffer = self.buffer.split(b'\n', 1)
                line = line.decode('utf-8').strip() + '\r\n'
                text += line
                if line.startswith(prefix):
                    return text
            data = self.socket.recv(4096)
            if not data:
                raise ConnectionError('connection closed by Cube')
            self.buffer += data
        raise socket.timeout('no answer from Cube')

    def request(self, command):
        # The answer starts with the same letter as the command, in upper case
        self.socket.sendall(command.encode('utf-8'))
        return self.read_until(command[0].upper() + ':')

    def send(self, command):
        try:
            self.response = self.request(command)
        except Exception:
            self.close()
            raise

    def disconnect(self):
        pass  # stays open, see close()

    def close(self):
        if self.socket:
            try:
                self.socket.sendall(b'q:\r\n')
            except Exception:
                pass
            self.socket.close()
        self.socket = None
