from setuptools import setup, find_packages

setup(
    name="jpegxl-toolkit",
    version="1.0.0",
    description="Production-grade JPEG XL compression toolkit with benchmarking and quality analysis",
    author="Dinesh Sai Kotipalli",
    author_email="kotipallidinesh2006@gmail.com",
    python_requires=">=3.9",
    packages=find_packages(),
    install_requires=[
        "imagecodecs>=2023.1.23",
        "Pillow>=9.5.0",
        "numpy>=1.24.0",
        "scikit-image>=0.21.0",
        "click>=8.1.0",
        "rich>=13.0.0",
        "tqdm>=4.65.0",
    ],
    entry_points={
        "console_scripts": [
            "jxl=jpegxl.cli:cli",
        ],
    },
    classifiers=[
        "Programming Language :: Python :: 3",
        "License :: OSI Approved :: MIT License",
        "Topic :: Multimedia :: Graphics",
    ],
)
