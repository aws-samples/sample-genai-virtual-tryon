import boto3

def get_function_name():
    cf = boto3.client('cloudformation')
    
    # Replace with your stack name
    stack_name = input("Enter your CloudFormation stack name: ")
    
    try:
        response = cf.describe_stacks(StackName=stack_name)
        outputs = response['Stacks'][0].get('Outputs', [])
        
        for output in outputs:
            if 'DataIngestion' in output['OutputKey']:
                print(f"Function name: {output['OutputValue']}")
                return output['OutputValue']
        
        # If no output found, list all functions with stack name
        lambda_client = boto3.client('lambda')
        functions = lambda_client.list_functions()
        
        for func in functions['Functions']:
            if stack_name.lower() in func['FunctionName'].lower() and 'dataingestion' in func['FunctionName'].lower():
                print(f"Found function: {func['FunctionName']}")
                return func['FunctionName']
                
    except Exception as e:
        print(f"Error: {e}")

if __name__ == "__main__":
    get_function_name()