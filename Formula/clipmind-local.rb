class ClipmindLocal < Formula
  desc "Search inside video transcripts and screen text locally"
  homepage "https://github.com/yy31104/clipmind"
  url "https://github.com/yy31104/clipmind/releases/download/v1.6.2/clipmind-1.6.2.tar.gz"
  sha256 "4fa1c9652add987cdf791fee65a21250f86b812684d39fabce5737bf6725ba00"
  license "MIT"

  depends_on "ffmpeg"
  depends_on "python@3.12"
  depends_on "uv"
  on_linux do
    depends_on "tesseract"
  end

  def install
    python = Formula["python@3.12"].opt_bin/"python3.12"
    system Formula["uv"].opt_bin/"uv", "venv", "--python", python, libexec
    system Formula["uv"].opt_bin/"uv", "pip", "install", "--python", libexec/"bin/python", "."
    bin.install_symlink libexec/"bin/clipmind" => "clipmind-local"
  end

  test do
    assert_match "analyze", shell_output("#{bin}/clipmind-local --help")
  end
end
