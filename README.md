# soapintrospect

This python script will process a wsdl file and attempt to generate a StepZen schema for it.

## Installation

Python version: 3.8 - 3.12

Create and activate a vertual environment:
```shell
> python3.12 -m venv .venv
> source ./.venv/bin/activate
```

Install **poetry**:
```shell
> pip install poetry
```

Install all script dependencies using poetry:
```shell
> poetry install --no-root
```

## Usage

```shell
usage: main.py [-h] [-o OUTPUT] wsdl

Process a WSDL file or URL.

positional arguments:
  wsdl                  The path or URL to the WSDL file.

options:
  -h, --help            show this help message and exit
  -o OUTPUT, --output OUTPUT
                        Optional output file to write to.
  
```

Examples:
```
> python main.py -o NumberConversion.graphql ./testwsdls/NumberConversion.wsdl

> python main.py -o CountryInfoService.graphql ./testwsdls/CountryInfoService.wsdl

> python main.py -o DeliverRole2_Fixed.graphql ./testwsdls/DeliverRole2_Fixed.wsdl

> python main.py -o Recruiting.graphql ./testwsdls/Recruiting.wsdl
```
