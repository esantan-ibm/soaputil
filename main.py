import argparse
import logging
import re
import sys
from typing import Optional, TextIO, Tuple

from jinja2 import Environment, FileSystemLoader
from lxml import etree
from zeep import Client
from zeep.exceptions import LookupError


# dictionary to hold all type definitions as we walk the structure
type_definitions = {}


def get_graphql_type(type_name: str) -> str:
    """
    Convert a given type name to its GraphQL equivalent.

    Args:
    type_name (str): The name of the type to convert, expected in lower case.

    Returns:
    str: The GraphQL type name equivalent, or "JSON" if no equivalent is found.

    """
    gql_type_map = {
        "string": "String",
        "integer": "Int",
        "boolean": "Boolean",
        "datetime": "DateTime",
        "date": "Date",
        "long": "Float",
        "float": "Float",
        "decimal": "Float",
        "unsignedlong": "Float",
    }

    # Standardize the type_name to lower case for case-insensitive matching
    normalized_type_name = type_name.lower()

    # Check the map for the GraphQL type
    if normalized_type_name not in gql_type_map:
        logger.warning(
            f"Type {type_name} not found in map, defaulting to JSON")
        return "JSON"

    return gql_type_map[normalized_type_name]


def get_simple_type(type_name: str) -> str:
    """ 
    Simplify the extraction of GraphQL type from a WSDL type.
    """
    pattern = r'xsd:(\w+)(\[\])?'
    match = re.match(pattern, type_name)
    if match:
        gql_type = get_graphql_type(match.group(1))
        return f"[{gql_type}]" if match.group(2) else gql_type

    logging.warning(f"Type {type_name} not found in map")
    return "JSON"


def process_match(match: Tuple[str, str], client: Client, suffix: Optional[str] = "") -> str:
    logger.info(f"Processing match: {match}")
    if match[1].startswith('xsd'):
        return_type = get_simple_type(match[1])
    else:
        # retrieve the type name from the match
        wsdl_type_name = match[1]
        # set flag for list or not, and remove the '[]' if it is a list
        is_list = False
        if wsdl_type_name.endswith('[]'):
            is_list = True
            wsdl_type_name = wsdl_type_name[:-2]

        # determine the field type name by removing any schema prefix
        field_type_name = wsdl_type_name.split(':')[1]
        # if there is a suffix, then append it to the field type name
        if suffix:
            field_type_name = f"{field_type_name}{suffix}"
        # set the name and type for the field, enclosing the type in [] if it is a list
        if is_list:
            return_type = f"[{field_type_name}]"
        else:
            return_type = field_type_name

        # see if we've already processed this type
        if field_type_name not in type_definitions:
            # if not, then we need to process it
            # first we need to see if the complex type is defined as a type or an element.
            # we first check for it with get_type, which will throw a LookupError if it is not found
            # if it is not found, then we check for it with get_element
            try:
                complex_type = client.get_type(wsdl_type_name)
            except LookupError:
                # if the complex type is not defined in the wsdl as a type, then it must be defined as an element
                logger.warning(f"  {wsdl_type_name} not found as a type")
                try:
                    complex_type = client.get_element(wsdl_type_name)
                except LookupError:
                    # if the complex type is not defined in the wsdl globally as an element, it must be defined locally
                    # so we will turn this into JSON
                    logger.warning(f"  {wsdl_type_name} not found as a global element")
                    return_type = "JSON"
            # prevent recursion on the type we are processing
            type_definitions[field_type_name] = {}
            # process the signature recursively, if the return type is not "JSON"
            if return_type != "JSON":
                type_definitions[field_type_name] = process_signature(
                    client, complex_type.signature(schema=client.wsdl.types), suffix=suffix)
    return return_type


def process_operation_signature(client: Client, sig: str, suffix: Optional[str] = "") -> dict:
    logger.info(f"Processing operation signature: {sig}")
    # the pattern to identify parameters of the signature
    pattern = r'(\w+): ([^,]+)'
    parameters = re.findall(pattern, sig)
    arguments = []
    # is this OK?
    for (pName, pType) in parameters:
        # now get the type names and check for lists
        logger.info(f"pName: {pName} and pType: {pType}")
        pattern = r'\{?([a-zA-Z0-9]+:[a-zA-Z0-9_-]+(?:\[\])?)\}?'
        typematch = re.search(pattern, pType)
        logger.info(f"pType: {pType} and typematch: {typematch}")
        if typematch:
            nsAndType = typematch.group(1)
            # update matches with the type name and whether it is a list or not
            match = (pName, nsAndType)
            arguments.append(match)
    fields = {}
    if len(arguments) == 0:
        logger.warning(f"no matches found for signature: {sig}")
    for match in arguments:
        fields[match[0]] = process_match(match, client, suffix=suffix)

    return fields


def process_signature(client: Client, sig: str, suffix: Optional[str] = "") -> dict:
    # first check to see if we have an operation signature or an element/type signature
    # if it is an operation signature, then we need to process it differently
    logger.info(f"Processing signature: {sig}")
    pattern = r'(\w+): \{?([a-zA-Z0-9]+:[a-zA-Z0-9_-]+(?:\[\])?)\}?'
    matches = re.findall(pattern, sig)
    fields = {}
    if len(matches) == 0:
        logger.warning(f"no matches found for signature: {sig}")
    for match in matches:
        fields[match[0]] = process_match(match, client, suffix=suffix)

    return fields


def prompt_for_services(services: list) -> list:
    """ Given a list of services from a wsdl, prompt the user for which to include."""
    selected_services = []
    for service in services:
        print(f"Include service {service.name}? (y/n)")
        answer = input()
        if answer == 'y':
            # ask for prefix to use in query name instead of the service name
            print(f"Enter prefix to use for service {service.name} (empty for none:")
            prefix = input()
            selected_services.append((service, prefix))
    return selected_services


def prompt_for_ports(ports: list) -> list:
    """ Given a list of ports from a service, prompt the user for which to include."""
    selected_ports = []
    for port in ports:
        print(f"Include port {port.name}? (y/n)")
        answer = input()
        if answer == 'y':
            # ask for prefix to use in query name instead of the port name
            print(f"Enter prefix to use for port {port.name} (empty for none):")
            prefix = input()
            selected_ports.append((port, prefix))
    return selected_ports


def output_type_definitions(file: TextIO):
    """ Output the collected type definitions to the file."""
    # configure jinja
    env = Environment(loader=FileSystemLoader(
        '.'), trim_blocks=True, lstrip_blocks=True)
    template = env.get_template("type_definitions.jinja")
    file.write(template.render(type_definitions=type_definitions))


def main(wsdl_location: str, output_file: Optional[str] = None):
    # Load the WSDL file
    try:
        client = Client(wsdl_location)
    except Exception as e:
        logger.error(f"Error loading WSDL file: {e}")
        sys.exit(1)

    # set output file if specified, otherwise use stdout
    if output_file:
        file = open(output_file, "w")
    else:
        file = sys.stdout

    # get the services, prompting if there is more than one
    services = list(client.wsdl.services.values())
    if (len(services) > 1):
        services = prompt_for_services(services)
    else:
        services = [(services[0], '')]

    for service, service_prefix in services:
        # get the ports, prompting if there is more than one
        ports = list(service.ports.values())
        if (len(ports) > 1):
            ports = prompt_for_ports(ports)
        else:
            ports = [(ports[0], '')]

        for port, port_prefix in ports:
            # get the port's http address
            address = port.binding_options['address']
            for operation in port.binding._operations.values():
                inp = operation.input
                out = operation.output
                input_sig = inp.signature()
                output_sig = out.signature()
                output_queries(client, file, service_prefix, port_prefix,
                               address, operation, input_sig, output_sig)
    # output graphql types for the collected type definitions
    output_type_definitions(file)
    # close the output file if it was opened
    if output_file:
        file.close()

# TODO: refactor this to clean it up


def output_queries(client, file, service_prefix, port_prefix, address, operation, input_sig, output_sig):
    file.write(f"## Input Signature: {input_sig}\n")
    file.write(f"## Output Signature: {output_sig}\n")
    # create query stub for the operation
    file.write(f"extend type Query {{\n")
    file.write(f"  {service_prefix}{port_prefix}{operation.name}")
    # if there is an input signature, then add the input parameters to the query
    if input_sig:
        # get types for input parameters
        input_dict = process_operation_signature(
            client, input_sig, suffix="Input")
        file.write("  (\n")
        complex_input = False
        for key, value in input_dict.items():
            file.write(f"    {key}: {value}\n")
            # check if we have a complex input type
            if value.endswith("Input"):
                complex_input = True
        file.write(f"  ): {service_prefix}{port_prefix}{operation.name}Output\n")

        # if we have any complex input types, we cannot create the raw xml
        # document for the operation, so we will output the @rest directive
        # with the postbody set to a placeholder
        if complex_input:
            postbody = """TODO: Replace with xml template for the operation"""
        else:
            args = {}
            for key in input_dict.keys():
                args[key] = '{{ .Get "' + key + '" }}'
            node = client.create_message(
                client.service, operation.name, **args)
            postbody = etree.tostring(
                node, pretty_print=True).decode('utf-8')
            # output the @rest directive
        file.write(f"  @rest(\n")
        file.write(f'    endpoint: "{address}"\n')
        file.write(f'    method: POST\n')
        file.write(f'    postbody: """\n')
        file.write(f"    {postbody}\n")
        file.write(f'    """\n')
        file.write(f'    transforms: [{{editor: "xml2json"}}]\n')
        file.write(
            f'    headers: [{{name: "Content-Type", value: "text/xml"}}]\n')
        file.write(f'    resultroot: "Envelope.Body.{operation.name}Response"\n')
        file.write(f"  )\n")
        file.write("\n")
    else:
        file.write(f": {service_prefix}{port_prefix}{operation.name}Output\n")
        # create raw xml document for the operation
        node = client.create_message(
            client.service, operation.name)
        # output the @rest directive
        file.write(f"  @rest(\n")
        file.write(f'    endpoint: "{address}"\n')
        file.write(f'    method: POST\n')
        file.write(f'    postbody: """\n')
        file.write(f"    {etree.tostring(node, pretty_print=True).decode('utf-8')}\n")
        file.write(f'    """\n')
        file.write(f'    transforms: [{{editor: "xml2json"}}]\n')
        file.write(
            f'    headers: [{{name: "Content-Type", value: "text/xml"}}]\n')
        file.write(f'    resultroot: "Envelope.Body.{operation.name}Response"\n')
        file.write(f"  )\n")
        file.write("\n")
    file.write("}\n")
    file.write("\n")
    output_dict = process_operation_signature(client, output_sig)
    # output graphql type definition for the operation
    file.write(f"type {service_prefix}{port_prefix}{operation.name}Output {{\n")
    for key, value in output_dict.items():
        file.write(f"  {key}: {value}\n")
    file.write("}\n")
    file.write("\n")


if __name__ == "__main__":
    # Create the parser
    parser = argparse.ArgumentParser(description="Process a WSDL file or URL.")
    parser.add_argument("wsdl", help="The path or URL to the WSDL file.")
    parser.add_argument("-o", "--output", help="Optional output file to write to.")
    
    # Add an argument for setting the log level
    parser.add_argument('--log', dest='log_level', default='INFO', choices=['DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL'],
                        help='Set the log level (default: %(default)s)')

    # Parse the command-line arguments
    args = parser.parse_args()

    # Set up logging based on the parsed log level
    logging.basicConfig(level=getattr(logging, args.log_level.upper(), None),
                        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
    logger = logging.getLogger(__name__)

    # Call the main function with the parsed arguments
    main(args.wsdl, args.output)
